import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional, Tuple
from uuid import UUID

import redis.asyncio as redis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger("url_shortener.cache")

REDIRECT_KEY_PREFIX = "redirect:link:"
REDIRECT_VER_PREFIX = "redirect:ver:"
DEDUPE_KEY_PREFIX = "dedupe:"

# Atomically set cache entry only if version has not changed since DB read started.
_SET_IF_VERSION_MATCHES_LUA = """
local cur = redis.call("GET", KEYS[2])
if cur == false then
    cur = "0"
end
if cur == ARGV[3] then
    redis.call("SET", KEYS[1], ARGV[1], "EX", tonumber(ARGV[2]))
    return 1
end
return 0
"""

# Atomically delete cached entry and bump version to block stale in-flight writes.
_INVALIDATE_LUA = """
redis.call("DEL", KEYS[1])
local v = redis.call("INCR", KEYS[2])
redis.call("EXPIRE", KEYS[2], tonumber(ARGV[1]))
return v
"""

_valkey_client: Optional[redis.Redis] = None


def create_valkey_client(url: Optional[str] = None) -> redis.Redis:
    """Create a configured async Valkey (Redis-compatible) client."""
    target_url = url or settings.VALKEY_URL
    return redis.from_url(
        target_url,
        decode_responses=True,
        socket_connect_timeout=settings.VALKEY_TIMEOUT_SECONDS,
        socket_timeout=settings.VALKEY_TIMEOUT_SECONDS,
        retry_on_timeout=False,
    )


def get_valkey_client() -> redis.Redis:
    """Return the shared Valkey client, creating it lazily if needed."""
    global _valkey_client
    if _valkey_client is None:
        _valkey_client = create_valkey_client()
    return _valkey_client


def set_valkey_client(client: Optional[redis.Redis]) -> None:
    """Override the shared Valkey client (primarily for tests)."""
    global _valkey_client
    _valkey_client = client


async def close_valkey() -> None:
    """Close the shared Valkey client cleanly on shutdown."""
    global _valkey_client
    if _valkey_client is not None:
        await _valkey_client.aclose()
        _valkey_client = None


async def ping_cache() -> bool:
    """Return True if Valkey responds to PING, False otherwise."""
    try:
        client = get_valkey_client()
        return bool(await client.ping())
    except (RedisError, OSError) as exc:
        logger.warning("Valkey ping failed: %s", exc)
        return False


async def get_cached_redirect(code: str) -> Tuple[Optional[dict[str, Any]], str]:
    """
    Fetch cached redirect data and current invalidation version in one round trip.
    Returns (cached_payload_or_None, version_token).
    On cache miss or Valkey error, returns (None, version_token_or_'0').
    """
    cache_key = f"{REDIRECT_KEY_PREFIX}{code}"
    ver_key = f"{REDIRECT_VER_PREFIX}{code}"
    try:
        client = get_valkey_client()
        raw_payload, raw_ver = await client.mget(cache_key, ver_key)
        version = raw_ver if raw_ver is not None else "0"
        if not raw_payload:
            return None, version

        data = json.loads(raw_payload)
        expires_at_iso = data.get("expires_at")
        if expires_at_iso:
            expires_at = datetime.fromisoformat(expires_at_iso)
            if expires_at <= datetime.now(timezone.utc):
                return None, version
        return data, version
    except (RedisError, OSError, ValueError, TypeError) as exc:
        logger.warning("Valkey read failed for code=%s, falling back to DB: %s", code, exc)
        return None, "0"


async def set_cached_redirect(
    code: str,
    link_id: UUID,
    destination_url: str,
    expires_at: Optional[datetime],
    expected_version: str,
) -> bool:
    """
    Cache an active redirect entry if its invalidation version still matches.
    TTL is capped at CACHE_TTL_SECONDS and never exceeds expires_at.
    """
    ttl = settings.CACHE_TTL_SECONDS
    if expires_at is not None:
        remaining = int((expires_at - datetime.now(timezone.utc)).total_seconds())
        if remaining <= 0:
            return False
        ttl = min(ttl, remaining)

    if ttl <= 0:
        return False

    cache_key = f"{REDIRECT_KEY_PREFIX}{code}"
    ver_key = f"{REDIRECT_VER_PREFIX}{code}"
    payload = json.dumps(
        {
            "link_id": str(link_id),
            "destination_url": destination_url,
            "expires_at": expires_at.isoformat() if expires_at is not None else None,
        }
    )

    try:
        client = get_valkey_client()
        written = await client.eval(
            _SET_IF_VERSION_MATCHES_LUA,
            2,
            cache_key,
            ver_key,
            payload,
            str(ttl),
            expected_version,
        )
        return bool(written)
    except (RedisError, OSError) as exc:
        logger.warning("Valkey write failed for code=%s: %s", code, exc)
        return False


async def invalidate_redirect(code: str) -> bool:
    """
    Invalidate cached redirect and bump version token.
    Must only be called AFTER the database commit succeeds.
    """
    cache_key = f"{REDIRECT_KEY_PREFIX}{code}"
    ver_key = f"{REDIRECT_VER_PREFIX}{code}"
    ver_ttl = max(settings.CACHE_TTL_SECONDS * 2, 3600)
    try:
        client = get_valkey_client()
        await client.eval(_INVALIDATE_LUA, 2, cache_key, ver_key, str(ver_ttl))
        return True
    except (RedisError, OSError) as exc:
        logger.error(
            "Valkey invalidation failed for code=%s; stale entry may remain cached "
            "up to %ss after Valkey recovers: %s",
            code,
            settings.CACHE_TTL_SECONDS,
            exc,
        )
        return False


async def should_record_click(link_id: UUID, ip_hash: str) -> bool:
    """
    Enforce short click deduplication window via atomic SET NX EX in Valkey.
    Falls back to recording the click if Valkey is unreachable.
    """
    window = settings.CLICK_DEDUPE_SECONDS
    if window <= 0:
        return True

    key = f"{DEDUPE_KEY_PREFIX}{link_id}:{ip_hash}"
    try:
        client = get_valkey_client()
        acquired = await client.set(key, "1", ex=window, nx=True)
        return bool(acquired)
    except (RedisError, OSError) as exc:
        logger.warning("Valkey dedupe check failed for link_id=%s: %s", link_id, exc)
        return True

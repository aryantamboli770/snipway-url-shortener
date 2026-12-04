import logging

from fastapi import Request
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.exceptions import AppException
from app.services.cache_service import get_valkey_client

logger = logging.getLogger("url_shortener.ratelimit")

_RATE_LIMIT_LUA = """
local count = redis.call("INCR", KEYS[1])
if count == 1 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[1]))
end
local ttl = redis.call("TTL", KEYS[1])
if ttl < 0 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[1]))
    ttl = tonumber(ARGV[1])
end
return {count, ttl}
"""


def get_client_ip(request: Request) -> str:
    """
    Resolve client IP address.
    Ignores proxy forwarding headers unless TRUST_PROXY_HEADERS is explicitly enabled.
    """
    if settings.TRUST_PROXY_HEADERS:
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            first_ip = forwarded_for.split(",", 1)[0].strip()
            if first_ip:
                return first_ip
        real_ip = request.headers.get("x-real-ip")
        if real_ip and real_ip.strip():
            return real_ip.strip()

    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def enforce_rate_limit(
    scope: str,
    identifier: str,
    limit: int,
    window_seconds: int = 60,
) -> None:
    """
    Enforce a fixed-window rate limit in Valkey.
    Fails open (allows traffic and logs a warning) if Valkey is unreachable.
    """
    if limit <= 0:
        return

    key = f"ratelimit:{scope}:{identifier}"
    try:
        client = get_valkey_client()
        result = await client.eval(
            _RATE_LIMIT_LUA,
            1,
            key,
            str(window_seconds),
        )
        count = int(result[0])
        ttl = max(1, int(result[1]))
    except (RedisError, OSError) as exc:
        logger.warning(
            "Valkey rate limiter unavailable for scope=%s; failing open: %s",
            scope,
            exc,
        )
        return

    if count > limit:
        raise AppException(
            status_code=429,
            code="RATE_LIMITED",
            message="Rate limit exceeded. Please try again later.",
            headers={"Retry-After": str(ttl)},
        )

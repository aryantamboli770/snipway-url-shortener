import ipaddress
import logging
from typing import Iterable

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


def _parse_trusted_networks(
    cidrs: Iterable[str],
) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    networks = []
    for raw in cidrs:
        cleaned = raw.strip()
        if not cleaned:
            continue
        try:
            networks.append(ipaddress.ip_network(cleaned, strict=False))
        except ValueError:
            logger.warning("Ignoring invalid TRUSTED_PROXY_CIDRS entry: %s", cleaned)
    return tuple(networks)


def _is_trusted_proxy(
    peer_ip: str,
    trusted_networks: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...],
) -> bool:
    try:
        addr = ipaddress.ip_address(peer_ip)
    except ValueError:
        return False
    return any(addr in net for net in trusted_networks)


def get_client_ip(request: Request) -> str:
    """
    Resolve the true client IP address without trusting spoofed headers.
    Proxy headers (X-Real-IP / X-Forwarded-For) are honored ONLY when
    TRUST_PROXY_HEADERS is enabled AND the immediate TCP peer is inside
    TRUSTED_PROXY_CIDRS.
    """
    peer_ip = request.client.host if request.client and request.client.host else "unknown"
    if not settings.TRUST_PROXY_HEADERS:
        return peer_ip

    trusted_networks = _parse_trusted_networks(settings.TRUSTED_PROXY_CIDRS)
    if not _is_trusted_proxy(peer_ip, trusted_networks):
        return peer_ip

    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        candidate = real_ip.strip()
        try:
            ipaddress.ip_address(candidate)
            return candidate
        except ValueError:
            pass

    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        hops = [h.strip() for h in forwarded_for.split(",") if h.strip()]
        # Walk right-to-left and pick the first valid IP outside trusted proxies
        for hop in reversed(hops):
            try:
                ipaddress.ip_address(hop)
            except ValueError:
                continue
            if not _is_trusted_proxy(hop, trusted_networks):
                return hop
        if hops:
            return hops[0]

    return peer_ip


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

import ipaddress
import re
from typing import Optional, Tuple
from urllib.parse import urlparse

from app.core.config import settings

MAX_URL_LENGTH = 2048
ALLOWED_SCHEMES = {"http", "https"}

RESERVED_IPS_V4 = (
    ipaddress.IPv4Network("0.0.0.0/8"),
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("100.64.0.0/10"),
    ipaddress.IPv4Network("127.0.0.0/8"),
    ipaddress.IPv4Network("169.254.0.0/16"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.0.0.0/24"),
    ipaddress.IPv4Network("192.0.2.0/24"),
    ipaddress.IPv4Network("192.168.0.0/16"),
    ipaddress.IPv4Network("198.18.0.0/15"),
    ipaddress.IPv4Network("198.51.100.0/24"),
    ipaddress.IPv4Network("203.0.113.0/24"),
    ipaddress.IPv4Network("224.0.0.0/4"),
    ipaddress.IPv4Network("240.0.0.0/4"),
)

RESERVED_IPS_V6 = (
    ipaddress.IPv6Network("::/128"),
    ipaddress.IPv6Network("::1/128"),
    ipaddress.IPv6Network("::ffff:0:0/96"),
    ipaddress.IPv6Network("64:ff9b::/96"),
    ipaddress.IPv6Network("100::/64"),
    ipaddress.IPv6Network("2001::/32"),
    ipaddress.IPv6Network("2001:10::/28"),
    ipaddress.IPv6Network("2001:20::/28"),
    ipaddress.IPv6Network("2001:db8::/32"),
    ipaddress.IPv6Network("2002::/16"),
    ipaddress.IPv6Network("fc00::/7"),
    ipaddress.IPv6Network("fe80::/10"),
    ipaddress.IPv6Network("ff00::/8"),
)

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "local",
    "broadcasthost",
}

BLOCKED_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".corp",
    ".home",
    ".lan",
)

_HEX_PART_RE = re.compile(r"^0[xX][0-9a-fA-F]+$")
_OCTAL_PART_RE = re.compile(r"^0[0-7]+$")
_DEC_PART_RE = re.compile(r"^(?:0|[1-9][0-9]*)$")


def _parse_ipv4_part(part: str) -> Optional[int]:
    """Parse a single IPv4 part in decimal, 0x-hex, or 0-octal form."""
    if _HEX_PART_RE.match(part):
        return int(part, 16)
    if _OCTAL_PART_RE.match(part):
        return int(part, 8)
    if _DEC_PART_RE.match(part):
        return int(part, 10)
    return None


def _parse_nonstandard_ipv4(host: str) -> Optional[ipaddress.IPv4Address]:
    """
    Parse decimal, hex, octal, and shorthand IPv4 literals (POSIX inet_aton rules),
    such as 2130706433, 0x7f000001, 0177.0.0.1, or 127.1.
    """
    cleaned = host[:-1] if host.endswith(".") else host
    if not cleaned:
        return None
    parts = cleaned.split(".")
    if not (1 <= len(parts) <= 4):
        return None

    nums: list[int] = []
    for part in parts:
        val = _parse_ipv4_part(part)
        if val is None or val < 0:
            return None
        nums.append(val)

    if len(nums) == 1:
        if nums[0] > 0xFFFFFFFF:
            return None
        return ipaddress.IPv4Address(nums[0])
    if len(nums) == 2:
        if nums[0] > 0xFF or nums[1] > 0xFFFFFF:
            return None
        return ipaddress.IPv4Address((nums[0] << 24) | nums[1])
    if len(nums) == 3:
        if nums[0] > 0xFF or nums[1] > 0xFF or nums[2] > 0xFFFF:
            return None
        return ipaddress.IPv4Address((nums[0] << 24) | (nums[1] << 16) | nums[2])
    if any(n > 0xFF for n in nums):
        return None
    return ipaddress.IPv4Address(
        (nums[0] << 24) | (nums[1] << 16) | (nums[2] << 8) | nums[3]
    )


def parse_ip_literal(
    host: str,
) -> Optional[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """
    Parse host if it is an IPv4 (including decimal/hex/octal/shorthand) or IPv6 literal.
    Returns None if host is a domain name.
    """
    if host.startswith("[") and host.endswith("]"):
        inner = host[1:-1]
        if "%" in inner:
            inner = inner.split("%", 1)[0]
        try:
            return ipaddress.IPv6Address(inner)
        except ValueError:
            return None

    try:
        return ipaddress.IPv4Address(host)
    except ValueError:
        pass

    nonstd_v4 = _parse_nonstandard_ipv4(host)
    if nonstd_v4 is not None:
        return nonstd_v4

    try:
        return ipaddress.IPv6Address(host)
    except ValueError:
        return None


def is_private_or_reserved_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    """Check if an IP address is private, reserved, loopback, link-local, or multicast."""
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True

    if isinstance(ip, ipaddress.IPv4Address):
        return any(ip in net for net in RESERVED_IPS_V4)

    if ip.ipv4_mapped is not None and is_private_or_reserved_ip(ip.ipv4_mapped):
        return True

    return any(ip in net for net in RESERVED_IPS_V6)


def is_hostname_blocked(hostname: str) -> bool:
    """Check if hostname is localhost, local/internal, or on the configured blocklist."""
    hostname_lower = hostname.lower().rstrip(".")
    if hostname_lower in BLOCKED_HOSTNAMES:
        return True
    if any(hostname_lower.endswith(suffix) for suffix in BLOCKED_SUFFIXES):
        return True
    for blocked in settings.BLOCKED_DOMAINS:
        domain = blocked.strip().lower().rstrip(".")
        if domain and (hostname_lower == domain or hostname_lower.endswith(f".{domain}")):
            return True
    return False


def _extract_host_and_port(parsed) -> Tuple[str, Optional[int]]:
    """Extract lowercase host (brackets stripped for IPv6) and effective port."""
    netloc = parsed.netloc
    if "@" in netloc:
        netloc = netloc.rsplit("@", 1)[-1]

    if netloc.startswith("["):
        end = netloc.find("]")
        host = netloc[1:end].lower() if end != -1 else netloc.lower()
        rest = netloc[end + 1 :] if end != -1 else ""
        port = int(rest[1:]) if rest.startswith(":") and rest[1:].isdigit() else None
    elif ":" in netloc:
        host_part, port_part = netloc.rsplit(":", 1)
        host = host_part.lower()
        port = int(port_part) if port_part.isdigit() else None
    else:
        host = netloc.lower()
        port = None

    if port is None:
        scheme = parsed.scheme.lower()
        if scheme == "http":
            port = 80
        elif scheme == "https":
            port = 443
    return host.rstrip("."), port


def is_redirect_loop(destination_url: str) -> bool:
    """Check if destination URL points back to our own short domain or public base URL."""
    try:
        parsed = urlparse(destination_url)
        dest_host, dest_port = _extract_host_and_port(parsed)
        if not dest_host:
            return False

        for candidate in (settings.SHORT_DOMAIN, settings.PUBLIC_BASE_URL):
            if not candidate:
                continue
            own_parsed = urlparse(candidate)
            own_host, own_port = _extract_host_and_port(own_parsed)
            if not own_host or dest_host != own_host:
                continue
            if dest_port == own_port or (
                dest_port in (80, 443) and own_port in (80, 443)
            ):
                return True
    except Exception:
        return False
    return False


def validate_url(destination_url: str) -> Tuple[bool, str]:
    """
    Validate a destination URL for the shortener.
    Note: Destination URLs are never fetched by the server; rejecting private/reserved
    IPs and local hostnames prevents client-side open redirects to local services and
    provides defense-in-depth rather than server-side SSRF protection.
    Returns (is_valid, error_message).
    """
    if not destination_url or not destination_url.strip():
        return False, "URL cannot be empty"

    if len(destination_url) > MAX_URL_LENGTH:
        return False, f"URL exceeds maximum length of {MAX_URL_LENGTH} characters"

    if destination_url != destination_url.strip():
        return False, "URL must not have leading or trailing whitespace"

    if any(ord(c) < 32 or ord(c) == 127 for c in destination_url):
        return False, "URL contains control characters"

    try:
        parsed = urlparse(destination_url)
    except Exception as exc:
        return False, f"Invalid URL format: {exc}"

    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        return False, "URL scheme must be http or https"

    if not parsed.netloc:
        return False, "URL must have a valid host"

    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return False, "URL must not contain embedded credentials"

    netloc = parsed.netloc
    if any(c.isspace() for c in netloc):
        return False, "URL host contains whitespace"

    # Extract host (preserving brackets for IPv6) and validate optional port
    if netloc.startswith("["):
        bracket_end = netloc.find("]")
        if bracket_end == -1:
            return False, "Invalid IPv6 host syntax"
        host = netloc[: bracket_end + 1]
        remainder = netloc[bracket_end + 1 :]
        if remainder:
            if not remainder.startswith(":") or not remainder[1:].isdigit():
                return False, "Invalid port in URL"
            port = int(remainder[1:])
            if not (1 <= port <= 65535):
                return False, "URL port out of valid range"
    else:
        if ":" in netloc:
            host, port_str = netloc.rsplit(":", 1)
            if not port_str.isdigit():
                return False, "Invalid port in URL"
            port = int(port_str)
            if not (1 <= port <= 65535):
                return False, "URL port out of valid range"
        else:
            host = netloc

    if not host or any(c.isspace() for c in host):
        return False, "URL must have a valid host without whitespace"

    ip_obj = parse_ip_literal(host)
    if ip_obj is not None:
        if is_private_or_reserved_ip(ip_obj):
            return (
                False,
                "URL targets a private, reserved, loopback, or link-local IP address",
            )
    else:
        if is_hostname_blocked(host):
            return False, "URL host is blocked (localhost, local, or blocklisted domain)"

    if is_redirect_loop(destination_url):
        return False, "URL points to our own short domain (redirect loop)"

    return True, ""

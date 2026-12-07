import pytest
from httpx import AsyncClient

from app.services.url_service import validate_url


VALID_URLS = [
    "http://example.com",
    "https://example.com/path/to/page?foo=bar&baz=1#section",
    "https://sub.domain.example.org:8443/api",
    "https://8.8.8.8/dns-query",
    "https://[2606:4700:4700::1111]/",
]

INVALID_URLS = [
    "",
    "   ",
    "https://example.com/" + ("a" * 2040),  # > 2048 chars
    " https://example.com",
    "https://example.com ",
    "javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "file:///etc/passwd",
    "ftp://example.com/file",
    "https://user:pass@example.com/path",
    "https://user@example.com/path",
    "https://example.com/\nheader",
    "https://example.com/\x00null",
    "https://example.com/\x7fdel",
    "https://bad host.com/path",
    "https://bad\thost.com/path",
    "http://localhost/admin",
    "https://LOCALHOST:8080/",
    "http://sub.localhost/test",
    "http://printer.local/status",
    "http://metadata.internal/latest",
    "http://127.0.0.1/admin",
    "http://10.0.0.1/secret",
    "http://172.16.5.4/",
    "http://192.168.1.1/",
    "http://169.254.169.254/latest/meta-data/",
    "http://0.0.0.0/",
    "http://100.64.0.1/",
    "http://224.0.0.1/",
    # Non-standard IPv4 forms (decimal, hex, octal, shorthand)
    "http://2130706433/",       # 127.0.0.1 in decimal
    "http://0x7f000001/",       # 127.0.0.1 in hex
    "http://0x7f.0.0.1/",       # dotted hex
    "http://0177.0.0.1/",       # dotted octal
    "http://017700000001/",     # single octal
    "http://127.1/",            # shorthand loopback
    "http://10.1/",             # shorthand 10.0.0.1
    # IPv6 loopback, link-local, unique local, IPv4-mapped
    "http://[::1]/",
    "http://[::]/",
    "http://[fe80::1]/",
    "http://[fe80::1%eth0]/",
    "http://[fc00::1]/",
    "http://[::ffff:127.0.0.1]/",
    "http://[::ffff:10.0.0.1]/",
    # Redirect loop against SHORT_DOMAIN (http://testserver in tests)
    "http://testserver/abc",
    "HTTP://TESTSERVER/abc",
    "https://testserver/abc",
]


class TestUrlValidationUnit:
    @pytest.mark.parametrize("url", VALID_URLS)
    def test_valid_urls_accepted(self, url: str):
        ok, err = validate_url(url)
        assert ok is True, f"Expected valid URL {url!r}, got error: {err}"

    @pytest.mark.parametrize("url", INVALID_URLS)
    def test_invalid_urls_rejected(self, url: str):
        ok, err = validate_url(url)
        assert ok is False, f"Expected invalid URL {url!r} to be rejected"
        assert err


class TestUrlValidationAPI:
    @pytest.mark.parametrize("url", INVALID_URLS)
    async def test_api_rejects_invalid_urls(
        self, client: AsyncClient, auth_headers: dict, url: str
    ):
        resp = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": url},
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["error"]["code"] == "INVALID_URL"
        assert body["error"]["message"]

    def test_redirect_loop_checks_public_base_url(self, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "https://go.snipway.example:8443")
        ok, err = validate_url("https://go.snipway.example:8443/abc")
        assert ok is False
        assert "redirect loop" in err.lower()

from httpx import AsyncClient

from app.core.config import settings
from app.services.cache_service import create_valkey_client, set_valkey_client


class TestRateLimits:
    async def test_register_rate_limit_429_with_retry_after(
        self, client: AsyncClient, db_session, monkeypatch
    ):
        monkeypatch.setattr(settings, "RATE_LIMIT_REGISTER_PER_MINUTE", 2)

        for i in range(2):
            r = await client.post(
                "/api/auth/register",
                json={"email": f"rl{i}@example.com", "password": "password123"},
            )
            assert r.status_code == 201

        blocked = await client.post(
            "/api/auth/register",
            json={"email": "rl2@example.com", "password": "password123"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert int(blocked.headers["retry-after"]) >= 1

    async def test_login_rate_limit_429_with_retry_after(
        self, client: AsyncClient, test_user, monkeypatch
    ):
        monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_PER_MINUTE", 2)

        for _ in range(2):
            r = await client.post(
                "/api/auth/login",
                json={"email": "test@example.com", "password": "wrongpassword"},
            )
            assert r.status_code == 401

        blocked = await client.post(
            "/api/auth/login",
            json={"email": "test@example.com", "password": "password123"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert int(blocked.headers["retry-after"]) >= 1

    async def test_create_link_rate_limit_429_with_retry_after(
        self, client: AsyncClient, auth_headers: dict, monkeypatch
    ):
        monkeypatch.setattr(settings, "RATE_LIMIT_CREATE_PER_MINUTE", 2)

        for i in range(2):
            r = await client.post(
                "/api/links",
                headers=auth_headers,
                json={"destination_url": f"https://example.com/{i}"},
            )
            assert r.status_code == 201

        blocked = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/3"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert int(blocked.headers["retry-after"]) >= 1

    async def test_redirect_rate_limit_429_with_retry_after(
        self, client: AsyncClient, auth_headers: dict, monkeypatch
    ):
        monkeypatch.setattr(settings, "RATE_LIMIT_REDIRECT_PER_MINUTE", 2)
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/rl", "custom_alias": "rl-go"},
        )
        assert created.status_code == 201

        for _ in range(2):
            r = await client.get("/rl-go", follow_redirects=False)
            assert r.status_code == 302

        blocked = await client.get("/rl-go", follow_redirects=False)
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert int(blocked.headers["retry-after"]) >= 1

    async def test_rate_limiter_fails_open_when_valkey_down(
        self, client: AsyncClient, test_user, auth_headers: dict, monkeypatch
    ):
        monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_PER_MINUTE", 1)
        monkeypatch.setattr(settings, "RATE_LIMIT_CREATE_PER_MINUTE", 1)

        down_client = create_valkey_client("redis://127.0.0.1:6399/1")
        set_valkey_client(down_client)
        try:
            for _ in range(3):
                login_resp = await client.post(
                    "/api/auth/login",
                    json={"email": "test@example.com", "password": "password123"},
                )
                assert login_resp.status_code == 200
        finally:
            await down_client.aclose()
            set_valkey_client(None)

    async def test_proxy_headers_ignored_unless_trusted(
        self, client: AsyncClient, auth_headers: dict, monkeypatch
    ):
        monkeypatch.setattr(settings, "RATE_LIMIT_REDIRECT_PER_MINUTE", 1)
        monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", False)

        await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/proxy", "custom_alias": "proxy-off"},
        )

        # Spoofing X-Forwarded-For does NOT bypass rate limit when TRUST_PROXY_HEADERS=False
        r1 = await client.get(
            "/proxy-off", headers={"X-Forwarded-For": "1.1.1.1"}, follow_redirects=False
        )
        r2 = await client.get(
            "/proxy-off", headers={"X-Forwarded-For": "2.2.2.2"}, follow_redirects=False
        )
        assert r1.status_code == 302
        assert r2.status_code == 429

        # When TRUST_PROXY_HEADERS=True and peer is in TRUSTED_PROXY_CIDRS, distinct forwarded IPs get distinct buckets
        monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
        monkeypatch.setattr(settings, "TRUSTED_PROXY_CIDRS", ["127.0.0.1/32"])
        r3 = await client.get(
            "/proxy-off", headers={"X-Forwarded-For": "3.3.3.3"}, follow_redirects=False
        )
        assert r3.status_code == 302

        # When peer IP (127.0.0.1) is NOT in TRUSTED_PROXY_CIDRS, spoofed headers are ignored
        monkeypatch.setattr(settings, "TRUSTED_PROXY_CIDRS", ["172.28.10.0/28"])
        r4 = await client.get(
            "/proxy-off", headers={"X-Real-IP": "4.4.4.4", "X-Forwarded-For": "4.4.4.4"}, follow_redirects=False
        )
        assert r4.status_code == 429

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.main import app
from app.services import link_service
from app.services.cache_service import (
    REDIRECT_KEY_PREFIX,
    create_valkey_client,
    get_valkey_client,
    set_valkey_client,
)


class TestRedirectCache:
    async def test_cache_hit_avoids_db_and_invalidates_on_update_delete_admin(
        self, client: AsyncClient, auth_headers: dict, admin_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/cached", "custom_alias": "cache-hit"},
        )
        assert created.status_code == 201
        link_id = created.json()["id"]

        # First redirect populates Valkey
        r1 = await client.get("/cache-hit", follow_redirects=False)
        assert r1.status_code == 302
        assert r1.headers["location"] == "https://example.com/cached"

        valkey = get_valkey_client()
        assert await valkey.get(f"{REDIRECT_KEY_PREFIX}cache-hit") is not None

        # Second redirect hits cache without querying DB
        with patch(
            "app.routers.redirect.get_link_by_code",
            new=AsyncMock(side_effect=AssertionError("DB should not be queried on cache hit")),
        ):
            r2 = await client.get("/cache-hit", follow_redirects=False)
        assert r2.status_code == 302
        assert r2.headers["location"] == "https://example.com/cached"

        # PATCH disable invalidates cache after DB commit
        patched = await client.patch(
            f"/api/links/{link_id}",
            headers=auth_headers,
            json={"is_active": False},
        )
        assert patched.status_code == 200
        assert await valkey.get(f"{REDIRECT_KEY_PREFIX}cache-hit") is None
        r3 = await client.get("/cache-hit", follow_redirects=False)
        assert r3.status_code == 410

        # Re-enable and warm cache again, then admin disable invalidates cache
        await client.patch(
            f"/api/links/{link_id}",
            headers=auth_headers,
            json={"is_active": True},
        )
        assert (await client.get("/cache-hit", follow_redirects=False)).status_code == 302
        assert await valkey.get(f"{REDIRECT_KEY_PREFIX}cache-hit") is not None

        admin_off = await client.post(
            f"/api/admin/links/{link_id}/disable",
            headers=admin_headers,
        )
        assert admin_off.status_code == 200
        assert await valkey.get(f"{REDIRECT_KEY_PREFIX}cache-hit") is None
        assert (await client.get("/cache-hit", follow_redirects=False)).status_code == 410

        # Re-enable, warm cache, then DELETE invalidates cache
        await client.patch(
            f"/api/links/{link_id}",
            headers=auth_headers,
            json={"is_active": True},
        )
        assert (await client.get("/cache-hit", follow_redirects=False)).status_code == 302
        assert await valkey.get(f"{REDIRECT_KEY_PREFIX}cache-hit") is not None

        deleted = await client.delete(f"/api/links/{link_id}", headers=auth_headers)
        assert deleted.status_code == 204
        assert await valkey.get(f"{REDIRECT_KEY_PREFIX}cache-hit") is None
        assert (await client.get("/cache-hit", follow_redirects=False)).status_code == 404

    async def test_cache_ttl_never_exceeds_expiry(
        self, client: AsyncClient, auth_headers: dict
    ):
        soon = (datetime.now(timezone.utc) + timedelta(seconds=15)).isoformat()
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={
                "destination_url": "https://example.com/ttl",
                "custom_alias": "short-ttl",
                "expires_at": soon,
            },
        )
        assert created.status_code == 201

        resp = await client.get("/short-ttl", follow_redirects=False)
        assert resp.status_code == 302

        valkey = get_valkey_client()
        ttl = await valkey.ttl(f"{REDIRECT_KEY_PREFIX}short-ttl")
        assert 1 <= ttl <= 15
        assert ttl < settings.CACHE_TTL_SECONDS

    async def test_stale_redirect_cannot_repopulate_cache_after_disable_race(
        self, client: AsyncClient, auth_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/race", "custom_alias": "race-cache"},
        )
        assert created.status_code == 201
        link_id = created.json()["id"]

        db_read_started = asyncio.Event()
        allow_redirect_to_continue = asyncio.Event()
        orig_get_link_by_code = link_service.get_link_by_code

        async def slow_get_link_by_code(db, code):
            row = await orig_get_link_by_code(db, code)
            db_read_started.set()
            await allow_redirect_to_continue.wait()
            return row

        with patch(
            "app.routers.redirect.get_link_by_code",
            side_effect=slow_get_link_by_code,
        ):
            # Start in-flight redirect that reads the active row before disable commits
            redirect_task = asyncio.create_task(
                client.get("/race-cache", follow_redirects=False)
            )
            await db_read_started.wait()

            # Concurrent disable commits to DB and invalidates cache
            disable_resp = await client.patch(
                f"/api/links/{link_id}",
                headers=auth_headers,
                json={"is_active": False},
            )
            assert disable_resp.status_code == 200

            # Let stale redirect finish and attempt cache write
            allow_redirect_to_continue.set()
            r1 = await redirect_task
            assert r1.status_code == 302

        # Cache MUST NOT contain stale active entry; next redirect sees 410 from DB
        valkey = get_valkey_client()
        assert await valkey.get(f"{REDIRECT_KEY_PREFIX}race-cache") is None

        r2 = await client.get("/race-cache", follow_redirects=False)
        assert r2.status_code == 410

    async def test_invalidation_not_called_if_db_commit_fails(
        self, client: AsyncClient, auth_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/fail", "custom_alias": "commit-fail"},
        )
        link_id = created.json()["id"]
        await client.get("/commit-fail", follow_redirects=False)

        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://testserver") as raw_client:
            with patch(
                "app.routers.links.invalidate_redirect",
                new=AsyncMock(),
            ) as mock_invalidate, patch(
                "sqlalchemy.ext.asyncio.AsyncSession.commit",
                new=AsyncMock(side_effect=RuntimeError("simulated commit failure")),
            ):
                resp = await raw_client.patch(
                    f"/api/links/{link_id}",
                    headers=auth_headers,
                    json={"is_active": False},
                )
                assert resp.status_code == 500
                assert resp.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"
                mock_invalidate.assert_not_called()

    async def test_cache_down_falls_back_to_postgresql(
        self, client: AsyncClient, auth_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/fallback", "custom_alias": "db-fallback"},
        )
        assert created.status_code == 201

        # Point Valkey client at an unused local port
        down_client = create_valkey_client("redis://127.0.0.1:6399/1")
        set_valkey_client(down_client)
        try:
            health = await client.get("/api/health")
            assert health.status_code == 200
            assert health.json() == {
                "status": "ok",
                "database": "connected",
                "cache": "disconnected",
            }

            redirect_resp = await client.get("/db-fallback", follow_redirects=False)
            assert redirect_resp.status_code == 302
            assert redirect_resp.headers["location"] == "https://example.com/fallback"
        finally:
            await down_client.aclose()
            set_valkey_client(None)

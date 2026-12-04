from datetime import datetime, timedelta, timezone

from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.link import Link


class TestRedirect:
    async def test_active_link_redirects_302_to_stored_url(
        self, client: AsyncClient, auth_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={
                "destination_url": "https://example.com/target?keep=1",
                "custom_alias": "go-here",
            },
        )
        assert created.status_code == 201

        resp = await client.get(
            "/go-here?next=https://evil.example",
            follow_redirects=False,
        )
        assert resp.status_code == 302
        assert resp.headers["location"] == "https://example.com/target?keep=1"

    async def test_unknown_code_returns_404(self, client: AsyncClient, db_session):
        resp = await client.get("/nonexistent99", follow_redirects=False)
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "NOT_FOUND"

    async def test_deleted_link_returns_404(
        self, client: AsyncClient, auth_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com", "custom_alias": "del-link"},
        )
        link_id = created.json()["id"]
        await client.delete(f"/api/links/{link_id}", headers=auth_headers)

        resp = await client.get("/del-link", follow_redirects=False)
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "NOT_FOUND"

    async def test_disabled_link_returns_410(
        self, client: AsyncClient, auth_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com", "custom_alias": "off-link"},
        )
        link_id = created.json()["id"]
        await client.patch(
            f"/api/links/{link_id}",
            headers=auth_headers,
            json={"is_active": False},
        )

        resp = await client.get("/off-link", follow_redirects=False)
        assert resp.status_code == 410
        assert resp.json()["error"]["code"] == "GONE"

    async def test_expired_link_returns_410(
        self, client: AsyncClient, auth_headers: dict, db_session: AsyncSession
    ):
        future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={
                "destination_url": "https://example.com",
                "custom_alias": "exp-link",
                "expires_at": future,
            },
        )
        link_id = created.json()["id"]

        past = datetime.now(timezone.utc) - timedelta(seconds=5)
        await db_session.execute(
            update(Link).where(Link.id == link_id).values(expires_at=past)
        )
        await db_session.commit()

        resp = await client.get("/exp-link", follow_redirects=False)
        assert resp.status_code == 410
        assert resp.json()["error"]["code"] == "GONE"

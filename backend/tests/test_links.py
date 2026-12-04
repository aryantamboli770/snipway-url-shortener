from datetime import datetime, timedelta, timezone
from uuid import uuid4

from httpx import AsyncClient


class TestLinkCRUD:
    async def test_create_generated_link(
        self, client: AsyncClient, auth_headers: dict
    ):
        response = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/docs?ref=pack"},
        )
        assert response.status_code == 201
        data = response.json()
        assert len(data["code"]) == 7
        assert data["destination_url"] == "https://example.com/docs?ref=pack"
        assert data["is_custom"] is False
        assert data["is_active"] is True
        assert data["expires_at"] is None
        assert data["deleted_at"] is None

    async def test_create_link_with_future_expiry(
        self, client: AsyncClient, auth_headers: dict
    ):
        future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        response = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com", "expires_at": future},
        )
        assert response.status_code == 201
        assert response.json()["expires_at"] is not None

    async def test_create_link_past_expiry_rejected(
        self, client: AsyncClient, auth_headers: dict
    ):
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        response = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com", "expires_at": past},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "EXPIRY_IN_PAST"

    async def test_update_link_active_and_expiry(
        self, client: AsyncClient, auth_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com"},
        )
        link_id = created.json()["id"]

        future = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
        patched = await client.patch(
            f"/api/links/{link_id}",
            headers=auth_headers,
            json={"is_active": False, "expires_at": future},
        )
        assert patched.status_code == 200
        assert patched.json()["is_active"] is False
        assert patched.json()["expires_at"] is not None

        # Clearing expires_at explicitly to null works
        cleared = await client.patch(
            f"/api/links/{link_id}",
            headers=auth_headers,
            json={"expires_at": None},
        )
        assert cleared.status_code == 200
        assert cleared.json()["expires_at"] is None

    async def test_update_link_past_expiry_rejected(
        self, client: AsyncClient, auth_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com"},
        )
        link_id = created.json()["id"]
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        response = await client.patch(
            f"/api/links/{link_id}",
            headers=auth_headers,
            json={"expires_at": past},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "EXPIRY_IN_PAST"

    async def test_delete_link_soft_deletes(
        self, client: AsyncClient, auth_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com"},
        )
        link_id = created.json()["id"]

        deleted = await client.delete(f"/api/links/{link_id}", headers=auth_headers)
        assert deleted.status_code == 204

        get_after = await client.get(f"/api/links/{link_id}", headers=auth_headers)
        assert get_after.status_code == 404

        list_after = await client.get("/api/links", headers=auth_headers)
        assert list_after.status_code == 200
        assert list_after.json()["total"] == 0


class TestLinkOwnership:
    async def test_other_user_cannot_read_update_or_delete_link(
        self, client: AsyncClient, auth_headers: dict, auth_headers2: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/private"},
        )
        link_id = created.json()["id"]

        get_resp = await client.get(f"/api/links/{link_id}", headers=auth_headers2)
        assert get_resp.status_code == 404
        assert get_resp.json()["error"]["code"] == "NOT_FOUND"

        patch_resp = await client.patch(
            f"/api/links/{link_id}",
            headers=auth_headers2,
            json={"is_active": False},
        )
        assert patch_resp.status_code == 404
        assert patch_resp.json()["error"]["code"] == "NOT_FOUND"

        del_resp = await client.delete(f"/api/links/{link_id}", headers=auth_headers2)
        assert del_resp.status_code == 404
        assert del_resp.json()["error"]["code"] == "NOT_FOUND"

    async def test_unknown_link_id_returns_404(
        self, client: AsyncClient, auth_headers: dict
    ):
        resp = await client.get(f"/api/links/{uuid4()}", headers=auth_headers)
        assert resp.status_code == 404


class TestLinkPagination:
    async def test_empty_link_list(self, client: AsyncClient, auth_headers: dict):
        resp = await client.get("/api/links", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data == {
            "items": [],
            "total": 0,
            "page": 1,
            "page_size": 20,
            "total_pages": 0,
        }

    async def test_pagination_pages_and_limits(
        self, client: AsyncClient, auth_headers: dict
    ):
        for i in range(5):
            r = await client.post(
                "/api/links",
                headers=auth_headers,
                json={"destination_url": f"https://example.com/{i}"},
            )
            assert r.status_code == 201

        page1 = await client.get("/api/links?page=1&page_size=2", headers=auth_headers)
        assert page1.status_code == 200
        d1 = page1.json()
        assert d1["total"] == 5
        assert d1["total_pages"] == 3
        assert len(d1["items"]) == 2

        page3 = await client.get("/api/links?page=3&page_size=2", headers=auth_headers)
        assert page3.status_code == 200
        assert len(page3.json()["items"]) == 1

        too_large = await client.get(
            "/api/links?page=1&page_size=101", headers=auth_headers
        )
        assert too_large.status_code == 422
        assert too_large.json()["error"]["code"] == "VALIDATION_ERROR"

        invalid_page = await client.get(
            "/api/links?page=0&page_size=10", headers=auth_headers
        )
        assert invalid_page.status_code == 422
        assert invalid_page.json()["error"]["code"] == "VALIDATION_ERROR"

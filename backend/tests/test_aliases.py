import pytest
from httpx import AsyncClient

from app.services.link_service import RESERVED_ALIASES


class TestCustomAliases:
    async def test_create_custom_alias_and_long_32_char_alias(
        self, client: AsyncClient, auth_headers: dict
    ):
        alias_32 = "a" * 32
        resp = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com", "custom_alias": alias_32},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["code"] == alias_32
        assert data["is_custom"] is True

    async def test_custom_alias_case_sensitive(
        self, client: AsyncClient, auth_headers: dict
    ):
        r1 = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/1", "custom_alias": "MyLink"},
        )
        r2 = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/2", "custom_alias": "mylink"},
        )
        assert r1.status_code == 201
        assert r2.status_code == 201

    async def test_duplicate_alias_returns_409(
        self, client: AsyncClient, auth_headers: dict, auth_headers2: dict
    ):
        r1 = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com", "custom_alias": "launch-2026"},
        )
        assert r1.status_code == 201

        r2 = await client.post(
            "/api/links",
            headers=auth_headers2,
            json={"destination_url": "https://example.org", "custom_alias": "launch-2026"},
        )
        assert r2.status_code == 409
        assert r2.json()["error"]["code"] == "ALIAS_EXISTS"

    @pytest.mark.parametrize("word", sorted(RESERVED_ALIASES))
    async def test_reserved_aliases_rejected(
        self, client: AsyncClient, auth_headers: dict, word: str
    ):
        for variant in (word, word.upper()):
            resp = await client.post(
                "/api/links",
                headers=auth_headers,
                json={"destination_url": "https://example.com", "custom_alias": variant},
            )
            assert resp.status_code == 400
            assert resp.json()["error"]["code"] == "INVALID_ALIAS"

    @pytest.mark.parametrize("bad_alias", ["", "ab", "a" * 33, "bad alias", "bad.alias", "a/b"])
    async def test_invalid_alias_formats_rejected(
        self, client: AsyncClient, auth_headers: dict, bad_alias: str
    ):
        resp = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com", "custom_alias": bad_alias},
        )
        assert resp.status_code == 400
        assert resp.json()["error"]["code"] == "INVALID_ALIAS"

    async def test_alias_availability_endpoint(
        self, client: AsyncClient, auth_headers: dict
    ):
        unauth = await client.get("/api/aliases/fresh-alias/available")
        assert unauth.status_code == 401

        avail = await client.get(
            "/api/aliases/fresh_alias-1/available", headers=auth_headers
        )
        assert avail.status_code == 200
        assert avail.json() == {"available": True, "alias": "fresh_alias-1"}

        reserved = await client.get("/api/aliases/ADMIN/available", headers=auth_headers)
        assert reserved.status_code == 200
        assert reserved.json() == {"available": False, "alias": "ADMIN"}

        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={
                "destination_url": "https://example.com",
                "custom_alias": "fresh_alias-1",
            },
        )
        assert created.status_code == 201

        taken = await client.get(
            "/api/aliases/fresh_alias-1/available", headers=auth_headers
        )
        assert taken.status_code == 200
        assert taken.json() == {"available": False, "alias": "fresh_alias-1"}

        # Soft-deleted alias remains unavailable to prevent hijacking
        await client.delete(
            f"/api/links/{created.json()['id']}", headers=auth_headers
        )
        still_taken = await client.get(
            "/api/aliases/fresh_alias-1/available", headers=auth_headers
        )
        assert still_taken.status_code == 200
        assert still_taken.json() == {"available": False, "alias": "fresh_alias-1"}

    def test_all_frontend_routes_are_reserved(self):
        frontend_routes = {"login", "register", "dashboard", "links", "analytics"}
        assert frontend_routes.issubset(RESERVED_ALIASES)

from httpx import AsyncClient


class TestHealthAndErrorFormat:
    async def test_health_ok(self, client: AsyncClient, db_session):
        resp = await client.get("/api/health")
        assert resp.status_code == 200
        assert resp.json() == {
            "status": "ok",
            "database": "connected",
            "cache": "connected",
        }

    async def test_public_config_endpoint(self, client: AsyncClient, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "https://snipway.example/")
        resp = await client.get("/api/config")
        assert resp.status_code == 200
        assert resp.json()["public_base_url"] == "https://snipway.example"

    async def test_validation_error_uses_standard_shape(
        self, client: AsyncClient, auth_headers: dict
    ):
        resp = await client.post(
            "/api/links",
            headers=auth_headers,
            json={},
        )
        assert resp.status_code == 422
        body = resp.json()
        assert set(body.keys()) == {"error"}
        assert set(body["error"].keys()) == {"code", "message"}
        assert body["error"]["code"] == "VALIDATION_ERROR"

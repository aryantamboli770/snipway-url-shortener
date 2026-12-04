import asyncio

from httpx import AsyncClient

from app.core.config import settings


class TestConcurrentRedirects:
    async def test_50_concurrent_redirects_with_analytics(
        self, client: AsyncClient, auth_headers: dict, monkeypatch
    ):
        monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
        monkeypatch.setattr(settings, "RATE_LIMIT_REDIRECT_PER_MINUTE", 500)
        monkeypatch.setattr(settings, "CLICK_DEDUPE_SECONDS", 0)

        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={
                "destination_url": "https://example.com/concurrent",
                "custom_alias": "conc-go",
            },
        )
        assert created.status_code == 201
        link_id = created.json()["id"]

        async def hit(i: int):
            return await client.get(
                "/conc-go",
                headers={
                    "X-Forwarded-For": f"198.51.100.{(i % 20) + 1}",
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
                },
                follow_redirects=False,
            )

        responses = await asyncio.gather(*(hit(i) for i in range(50)))
        assert all(r.status_code == 302 for r in responses)

        analytics = await client.get(
            f"/api/links/{link_id}/analytics", headers=auth_headers
        )
        assert analytics.status_code == 200
        body = analytics.json()
        assert body["total_clicks"] == 50
        assert body["sum_of_daily_unique_visitors"] == 20

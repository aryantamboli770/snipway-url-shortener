import asyncio
from unittest.mock import patch

from httpx import AsyncClient


class TestConcurrentAliases:
    async def test_20_concurrent_requests_same_alias(
        self, client: AsyncClient, auth_headers: dict
    ):
        async def attempt():
            return await client.post(
                "/api/links",
                headers=auth_headers,
                json={
                    "destination_url": "https://example.com/race",
                    "custom_alias": "race-condition-alias",
                },
            )

        responses = await asyncio.gather(*(attempt() for _ in range(20)))
        statuses = [r.status_code for r in responses]
        assert statuses.count(201) == 1
        assert statuses.count(409) == 19
        assert all(s in (201, 409) for s in statuses)


class TestCodeCollisionRetry:
    async def test_code_collision_retries_and_succeeds(
        self, client: AsyncClient, auth_headers: dict
    ):
        first = await client.post(
            "/api/links",
            headers=auth_headers,
            json={
                "destination_url": "https://example.com/first",
                "custom_alias": "ColCode",
            },
        )
        assert first.status_code == 201

        generated = iter(["ColCode", "ColCode", "ColCode", "Fresh99"])
        with patch(
            "app.services.link_service.generate_short_code",
            side_effect=lambda: next(generated),
        ):
            second = await client.post(
                "/api/links",
                headers=auth_headers,
                json={"destination_url": "https://example.com/second"},
            )
        assert second.status_code == 201
        assert second.json()["code"] == "Fresh99"

    async def test_code_collision_exhausts_retries_cleanly(
        self, client: AsyncClient, auth_headers: dict
    ):
        first = await client.post(
            "/api/links",
            headers=auth_headers,
            json={
                "destination_url": "https://example.com/first",
                "custom_alias": "Always1",
            },
        )
        assert first.status_code == 201

        with patch(
            "app.services.link_service.generate_short_code",
            return_value="Always1",
        ):
            failed = await client.post(
                "/api/links",
                headers=auth_headers,
                json={"destination_url": "https://example.com/second"},
            )
        assert failed.status_code == 500
        assert failed.json()["error"]["code"] == "CODE_GENERATION_FAILED"

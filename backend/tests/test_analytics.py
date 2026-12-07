from datetime import datetime, timedelta, timezone
from uuid import UUID

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.click import Click
from app.services.analytics_service import compute_daily_ip_hash
from app.services.cache_service import get_valkey_client


class TestClickTrackingAndAnalytics:
    async def test_redirect_records_privacy_preserving_click_and_dedupes(
        self, client: AsyncClient, auth_headers: dict, db_session: AsyncSession
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/track", "custom_alias": "trk-1"},
        )
        link_id = UUID(created.json()["id"])

        headers = {
            "Referer": "https://News.YCombinator.com/item?id=12345&token=secret",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        }
        for _ in range(4):
            r = await client.get("/trk-1", headers=headers, follow_redirects=False)
            assert r.status_code == 302

        rows = (
            await db_session.execute(select(Click).where(Click.link_id == link_id))
        ).scalars().all()
        assert len(rows) == 1
        click_row = rows[0]
        assert click_row.clicked_at.tzinfo is not None
        assert click_row.referrer_domain == "news.ycombinator.com"
        assert click_row.device_category == "desktop"
        assert click_row.is_bot is False
        assert len(click_row.ip_hash) == 64
        assert "127.0.0.1" not in click_row.ip_hash

        # Clearing dedupe key simulates window expiration -> next click IS recorded
        valkey = get_valkey_client()
        await valkey.delete(f"dedupe:{link_id}:{click_row.ip_hash}")
        r_after = await client.get("/trk-1", headers=headers, follow_redirects=False)
        assert r_after.status_code == 302

        rows_after = (
            await db_session.execute(select(Click).where(Click.link_id == link_id))
        ).scalars().all()
        assert len(rows_after) == 2

    async def test_bot_and_device_classification_and_owner_analytics(
        self,
        client: AsyncClient,
        auth_headers: dict,
        auth_headers2: dict,
        db_session: AsyncSession,
        monkeypatch,
    ):
        monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
        monkeypatch.setattr(settings, "CLICK_DEDUPE_SECONDS", 60)

        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/ua", "custom_alias": "ua-test"},
        )
        link_id = created.json()["id"]

        requests = [
            ("198.51.100.9", "https://github.com/org/repo", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"),
            ("198.51.100.10", "https://google.com/search?q=x", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148"),
            ("198.51.100.11", "https://github.com/org/repo", "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)"),
            ("198.51.100.12", None, "curl/8.4.0"),
            ("198.51.100.13", None, "Googlebot/2.1 (+http://www.google.com/bot.html)"),
            ("198.51.100.14", "not-a-valid-url", ""),  # Empty UA -> bot, bad referer -> direct
            ("198.51.100.15", "https://google.com/other", "CustomClient/1.0"),  # Unknown device
        ]
        for ip, ref, ua in requests:
            hdrs = {"X-Forwarded-For": ip, "User-Agent": ua}
            if ref is not None:
                hdrs["Referer"] = ref
            r = await client.get("/ua-test", headers=hdrs, follow_redirects=False)
            assert r.status_code == 302

        # Unauthenticated -> 401
        unauth = await client.get(f"/api/links/{link_id}/analytics")
        assert unauth.status_code == 401

        # Non-owner -> 404
        forbidden = await client.get(
            f"/api/links/{link_id}/analytics", headers=auth_headers2
        )
        assert forbidden.status_code == 404

        analytics = await client.get(
            f"/api/links/{link_id}/analytics", headers=auth_headers
        )
        assert analytics.status_code == 200
        body = analytics.json()
        assert body["total_clicks"] == 7
        assert body["bot_clicks"] == 3
        assert body["sum_of_daily_unique_visitors"] == 7
        assert {d["device_category"]: d["count"] for d in body["devices"]} == {
            "bot": 3,
            "desktop": 1,
            "mobile": 1,
            "tablet": 1,
            "unknown": 1,
        }
        assert {r["referrer_domain"]: r["count"] for r in body["top_referrers"]} == {
            "direct": 3,
            "github.com": 2,
            "google.com": 2,
        }

        # Verify raw IP addresses are never stored in DB or returned in analytics
        stored_clicks = (
            await db_session.execute(select(Click).where(Click.link_id == UUID(link_id)))
        ).scalars().all()
        assert len(stored_clicks) == 7
        raw_ips = [ip for ip, _, _ in requests]
        for row in stored_clicks:
            assert len(row.ip_hash) == 64
            for raw_ip in raw_ips:
                assert raw_ip not in row.ip_hash
                assert raw_ip not in (row.referrer_domain or "")
        assert "198.51.100." not in analytics.text

    async def test_empty_link_analytics(
        self, client: AsyncClient, auth_headers: dict
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/empty", "custom_alias": "no-clicks"},
        )
        link_id = created.json()["id"]

        resp = await client.get(f"/api/links/{link_id}/analytics", headers=auth_headers)
        assert resp.status_code == 200
        assert resp.json() == {
            "link_id": link_id,
            "code": "no-clicks",
            "start_date": None,
            "end_date": None,
            "total_clicks": 0,
            "bot_clicks": 0,
            "sum_of_daily_unique_visitors": 0,
            "clicks_by_day": [],
            "top_referrers": [],
            "devices": [],
        }

    async def test_utc_date_range_inclusive_end_date_and_timezone_boundaries(
        self, client: AsyncClient, auth_headers: dict, db_session: AsyncSession
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/dates", "custom_alias": "utc-dates"},
        )
        link_id = UUID(created.json()["id"])

        before_day1 = datetime(2026, 11, 30, 23, 59, 59, 999999, tzinfo=timezone.utc)
        day1_start = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
        day1_end = datetime(2026, 12, 1, 23, 59, 59, 999999, tzinfo=timezone.utc)
        day2_start = datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone.utc)
        # Non-UTC offset: 2026-12-01T20:00:00-05:00 == 2026-12-02T01:00:00Z (UTC Dec 2!)
        offset_utc_day2 = datetime(
            2026, 12, 1, 20, 0, 0, tzinfo=timezone(timedelta(hours=-5))
        )

        db_session.add_all(
            [
                Click(
                    link_id=link_id,
                    clicked_at=before_day1,
                    referrer_domain=None,
                    device_category="desktop",
                    ip_hash=compute_daily_ip_hash("203.0.113.5", before_day1),
                    is_bot=False,
                ),
                Click(
                    link_id=link_id,
                    clicked_at=day1_start,
                    referrer_domain="a.example",
                    device_category="desktop",
                    ip_hash=compute_daily_ip_hash("203.0.113.5", day1_start),
                    is_bot=False,
                ),
                Click(
                    link_id=link_id,
                    clicked_at=day1_end,
                    referrer_domain="a.example",
                    device_category="desktop",
                    ip_hash=compute_daily_ip_hash("203.0.113.5", day1_end),
                    is_bot=False,
                ),
                Click(
                    link_id=link_id,
                    clicked_at=day2_start,
                    referrer_domain="b.example",
                    device_category="mobile",
                    ip_hash=compute_daily_ip_hash("203.0.113.5", day2_start),
                    is_bot=False,
                ),
                Click(
                    link_id=link_id,
                    clicked_at=offset_utc_day2,
                    referrer_domain="b.example",
                    device_category="mobile",
                    ip_hash=compute_daily_ip_hash("203.0.113.99", offset_utc_day2),
                    is_bot=False,
                ),
            ]
        )
        await db_session.commit()

        # Single-day query: start_date == end_date == 2026-12-01 (inclusive of 23:59:59.999999Z, excludes UTC Dec 2)
        dec1 = await client.get(
            f"/api/links/{link_id}/analytics?start_date=2026-12-01&end_date=2026-12-01",
            headers=auth_headers,
        )
        assert dec1.status_code == 200
        d1 = dec1.json()
        assert d1["total_clicks"] == 2
        assert d1["sum_of_daily_unique_visitors"] == 1
        assert d1["clicks_by_day"] == [
            {"date": "2026-12-01", "total_clicks": 2, "unique_visitors": 1}
        ]

        # Multi-day query: Dec 1 to Dec 2 -> includes offset_utc_day2 under 2026-12-02 UTC
        dec1_to_2 = await client.get(
            f"/api/links/{link_id}/analytics?start_date=2026-12-01&end_date=2026-12-02",
            headers=auth_headers,
        )
        assert dec1_to_2.status_code == 200
        d12 = dec1_to_2.json()
        assert d12["total_clicks"] == 4
        assert d12["sum_of_daily_unique_visitors"] == 3  # 1 on Dec 1 + 2 on Dec 2
        assert d12["clicks_by_day"] == [
            {"date": "2026-12-01", "total_clicks": 2, "unique_visitors": 1},
            {"date": "2026-12-02", "total_clicks": 2, "unique_visitors": 2},
        ]

        # Open-ended start_date only & end_date only
        start_only = await client.get(
            f"/api/links/{link_id}/analytics?start_date=2026-12-02",
            headers=auth_headers,
        )
        assert start_only.status_code == 200
        assert start_only.json()["total_clicks"] == 2

        end_only = await client.get(
            f"/api/links/{link_id}/analytics?end_date=2026-11-30",
            headers=auth_headers,
        )
        assert end_only.status_code == 200
        assert end_only.json()["total_clicks"] == 1

        # Invalid date range rejected
        invalid = await client.get(
            f"/api/links/{link_id}/analytics?start_date=2026-12-05&end_date=2026-12-01",
            headers=auth_headers,
        )
        assert invalid.status_code == 400
        assert invalid.json()["error"]["code"] == "INVALID_DATE_RANGE"

    async def test_top_referrers_limit_20_and_descending_order(
        self, client: AsyncClient, auth_headers: dict, db_session: AsyncSession
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/refs", "custom_alias": "ref-top20"},
        )
        link_id = UUID(created.json()["id"])
        now = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)

        clicks_to_add = []
        for idx in range(25):
            count = idx + 1  # ref-24 has 25 clicks, ref-00 has 1 click
            for c in range(count):
                clicks_to_add.append(
                    Click(
                        link_id=link_id,
                        clicked_at=now,
                        referrer_domain=f"ref-{idx:02d}.example",
                        device_category="desktop",
                        ip_hash=compute_daily_ip_hash(f"198.51.100.{c + 1}", now),
                        is_bot=False,
                    )
                )
        db_session.add_all(clicks_to_add)
        await db_session.commit()

        resp = await client.get(f"/api/links/{link_id}/analytics", headers=auth_headers)
        assert resp.status_code == 200
        refs = resp.json()["top_referrers"]
        assert len(refs) == 20
        assert refs[0] == {"referrer_domain": "ref-24.example", "count": 25}
        assert refs[-1] == {"referrer_domain": "ref-05.example", "count": 6}

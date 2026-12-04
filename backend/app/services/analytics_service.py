import hashlib
import hmac
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Tuple
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import case, cast, Date, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppException
from app.db.session import async_session_maker
from app.models.click import Click
from app.models.link import Link
from app.schemas.analytics import (
    DailyClicksItem,
    DeviceCountItem,
    LinkAnalyticsResponse,
    ReferrerCountItem,
)
from app.services.cache_service import should_record_click

logger = logging.getLogger("url_shortener.analytics")

_BOT_MARKERS = (
    "bot",
    "crawler",
    "spider",
    "slurp",
    "curl/",
    "wget/",
    "python-requests",
    "python-httpx",
    "httpx",
    "aiohttp",
    "go-http-client",
    "java/",
    "scrapy",
    "headless",
    "puppeteer",
    "playwright",
    "selenium",
    "bingpreview",
    "facebookexternalhit",
    "whatsapp",
    "slackbot",
    "discordbot",
    "telegrambot",
    "twitterbot",
    "linkedinbot",
    "postman",
    "insomnia",
)

_TABLET_MARKERS = (
    "ipad",
    "tablet",
    "kindle",
    "silk",
    "playbook",
    "nexus 7",
    "nexus 10",
)

_MOBILE_MARKERS = (
    "mobile",
    "iphone",
    "ipod",
    "android",
    "blackberry",
    "windows phone",
    "opera mini",
    "iemobile",
)

_DESKTOP_MARKERS = (
    "windows",
    "macintosh",
    "mac os x",
    "linux",
    "x11",
    "cros",
    "ubuntu",
    "fedora",
)


def compute_daily_ip_hash(client_ip: str, now: datetime) -> str:
    """
    Compute a keyed HMAC-SHA256 hash scoped to the current UTC day.
    Raw IP addresses are never persisted.
    """
    utc_day = now.astimezone(timezone.utc).strftime("%Y-%m-%d")
    message = f"{utc_day}:{client_ip}".encode("utf-8")
    key = settings.IP_HASH_SECRET.encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def extract_referrer_domain(referer_header: Optional[str]) -> Optional[str]:
    """Extract only the lowercased hostname from a Referer header."""
    if not referer_header:
        return None
    try:
        parsed = urlparse(referer_header.strip())
        if parsed.hostname:
            return parsed.hostname.lower()[:255]
    except Exception:
        return None
    return None


def classify_user_agent(user_agent: Optional[str]) -> Tuple[str, bool]:
    """
    Classify User-Agent into (device_category, is_bot).
    device_category is one of: bot, tablet, mobile, desktop, unknown.
    """
    if not user_agent or not user_agent.strip():
        return "bot", True

    ua = user_agent.lower()
    if any(marker in ua for marker in _BOT_MARKERS):
        return "bot", True

    if any(marker in ua for marker in _TABLET_MARKERS) or (
        "android" in ua and "mobile" not in ua
    ):
        return "tablet", False

    if any(marker in ua for marker in _MOBILE_MARKERS):
        return "mobile", False

    if any(marker in ua for marker in _DESKTOP_MARKERS):
        return "desktop", False

    return "unknown", False


async def record_click_event(
    link_id: UUID,
    client_ip: str,
    referer_header: Optional[str],
    user_agent: Optional[str],
    clicked_at: Optional[datetime] = None,
) -> None:
    """
    Background task to deduplicate and persist a privacy-preserving click event.
    Runs after the 302 response has been prepared so redirects are not delayed.
    """
    now = clicked_at or datetime.now(timezone.utc)
    ip_hash = compute_daily_ip_hash(client_ip, now)

    try:
        if not await should_record_click(link_id, ip_hash):
            return

        referrer_domain = extract_referrer_domain(referer_header)
        device_category, is_bot = classify_user_agent(user_agent)

        async with async_session_maker() as session:
            session.add(
                Click(
                    link_id=link_id,
                    clicked_at=now,
                    referrer_domain=referrer_domain,
                    device_category=device_category,
                    ip_hash=ip_hash,
                    is_bot=is_bot,
                )
            )
            await session.commit()
    except Exception as exc:
        logger.warning("Failed to record click for link_id=%s: %s", link_id, exc)


async def get_link_analytics(
    db: AsyncSession,
    link: Link,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> LinkAnalyticsResponse:
    """
    Compute owner-only analytics for a link within optional UTC date bounds.
    Both start_date and end_date are inclusive in UTC.
    """
    if start_date is not None and end_date is not None and start_date > end_date:
        raise AppException(
            status_code=400,
            code="INVALID_DATE_RANGE",
            message="start_date must be on or before end_date",
        )

    conditions = [Click.link_id == link.id]
    if start_date is not None:
        start_dt = datetime(
            start_date.year, start_date.month, start_date.day, tzinfo=timezone.utc
        )
        conditions.append(Click.clicked_at >= start_dt)
    if end_date is not None:
        end_dt_exclusive = datetime(
            end_date.year, end_date.month, end_date.day, tzinfo=timezone.utc
        ) + timedelta(days=1)
        conditions.append(Click.clicked_at < end_dt_exclusive)

    # Totals (total clicks & bot clicks)
    totals_stmt = select(
        func.count(Click.id),
        func.coalesce(func.sum(case((Click.is_bot.is_(True), 1), else_=0)), 0),
    ).where(*conditions)
    totals_row = (await db.execute(totals_stmt)).one()
    total_clicks = int(totals_row[0] or 0)
    bot_clicks = int(totals_row[1] or 0)

    # Daily breakdown in UTC
    utc_day_expr = cast(func.timezone("UTC", Click.clicked_at), Date)
    daily_stmt = (
        select(
            utc_day_expr.label("day"),
            func.count(Click.id).label("total"),
            func.count(func.distinct(Click.ip_hash)).label("uniques"),
        )
        .where(*conditions)
        .group_by(utc_day_expr)
        .order_by(utc_day_expr.asc())
    )
    daily_rows = (await db.execute(daily_stmt)).all()
    clicks_by_day = [
        DailyClicksItem(
            date=row.day,
            total_clicks=int(row.total),
            unique_visitors=int(row.uniques),
        )
        for row in daily_rows
    ]
    sum_of_daily_unique_visitors = sum(item.unique_visitors for item in clicks_by_day)

    # Top referrers
    ref_expr = func.coalesce(Click.referrer_domain, "direct")
    ref_stmt = (
        select(ref_expr.label("ref"), func.count(Click.id).label("cnt"))
        .where(*conditions)
        .group_by(ref_expr)
        .order_by(func.count(Click.id).desc(), ref_expr.asc())
        .limit(20)
    )
    top_referrers = [
        ReferrerCountItem(referrer_domain=row.ref, count=int(row.cnt))
        for row in (await db.execute(ref_stmt)).all()
    ]

    # Device category breakdown
    device_stmt = (
        select(Click.device_category, func.count(Click.id).label("cnt"))
        .where(*conditions)
        .group_by(Click.device_category)
        .order_by(func.count(Click.id).desc(), Click.device_category.asc())
    )
    devices = [
        DeviceCountItem(device_category=row.device_category, count=int(row.cnt))
        for row in (await db.execute(device_stmt)).all()
    ]

    return LinkAnalyticsResponse(
        link_id=link.id,
        code=link.code,
        start_date=start_date,
        end_date=end_date,
        total_clicks=total_clicks,
        bot_clicks=bot_clicks,
        sum_of_daily_unique_visitors=sum_of_daily_unique_visitors,
        clicks_by_day=clicks_by_day,
        top_referrers=top_referrers,
        devices=devices,
    )

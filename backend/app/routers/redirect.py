from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppException
from app.db.session import get_db
from app.services.analytics_service import record_click_event
from app.services.cache_service import get_cached_redirect, set_cached_redirect
from app.services.link_service import get_link_by_code
from app.services.rate_limit_service import enforce_rate_limit, get_client_ip

router = APIRouter(tags=["redirect"])


@router.get("/{code}")
async def redirect_to_destination(
    code: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Redirect short code to stored destination URL with caching and async click tracking."""
    client_ip = get_client_ip(request)
    await enforce_rate_limit(
        "redirect",
        client_ip,
        settings.RATE_LIMIT_REDIRECT_PER_MINUTE,
    )

    referer = request.headers.get("referer")
    user_agent = request.headers.get("user-agent")

    cached, version = await get_cached_redirect(code)
    if cached is not None:
        background_tasks.add_task(
            record_click_event,
            UUID(cached["link_id"]),
            client_ip,
            referer,
            user_agent,
        )
        return RedirectResponse(
            url=cached["destination_url"],
            status_code=status.HTTP_302_FOUND,
        )

    link = await get_link_by_code(db, code)

    if link is None or link.deleted_at is not None:
        raise AppException(
            status_code=status.HTTP_404_NOT_FOUND,
            code="NOT_FOUND",
            message="Short link not found",
        )

    if not link.is_active:
        raise AppException(
            status_code=status.HTTP_410_GONE,
            code="GONE",
            message="Short link is disabled",
        )

    if link.expires_at is not None and link.expires_at <= datetime.now(timezone.utc):
        raise AppException(
            status_code=status.HTTP_410_GONE,
            code="GONE",
            message="Short link has expired",
        )

    await set_cached_redirect(
        code=code,
        link_id=link.id,
        destination_url=link.destination_url,
        expires_at=link.expires_at,
        expected_version=version,
    )

    background_tasks.add_task(
        record_click_event,
        link.id,
        client_ip,
        referer,
        user_agent,
    )

    return RedirectResponse(
        url=link.destination_url,
        status_code=status.HTTP_302_FOUND,
    )

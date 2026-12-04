from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.db.session import get_db
from app.services.link_service import get_link_by_code

router = APIRouter(tags=["redirect"])


@router.get("/{code}")
async def redirect_to_destination(
    code: str,
    db: AsyncSession = Depends(get_db),
):
    """Redirect short code to stored destination URL with 302, 404, or 410."""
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

    return RedirectResponse(url=link.destination_url, status_code=status.HTTP_302_FOUND)

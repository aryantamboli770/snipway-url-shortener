from datetime import date
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.analytics import LinkAnalyticsResponse
from app.schemas.link import (
    LinkCreateRequest,
    LinkListResponse,
    LinkResponse,
    LinkUpdateRequest,
)
from app.services.analytics_service import get_link_analytics
from app.services.auth_service import get_current_user_dep
from app.services.cache_service import invalidate_redirect
from app.services.link_service import (
    create_link,
    delete_link,
    get_link_by_id,
    get_user_links,
    update_link,
)
from app.services.rate_limit_service import enforce_rate_limit

router = APIRouter(prefix="/api/links", tags=["links"])


@router.post("", response_model=LinkResponse, status_code=status.HTTP_201_CREATED)
async def create_short_link(
    data: LinkCreateRequest,
    user: User = Depends(get_current_user_dep),
    db: AsyncSession = Depends(get_db),
):
    """Create a new short link."""
    await enforce_rate_limit(
        "create_link",
        str(user.id),
        settings.RATE_LIMIT_CREATE_PER_MINUTE,
    )
    link = await create_link(db, user, data)
    return LinkResponse.model_validate(link)


@router.get("", response_model=LinkListResponse)
async def list_links(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user_dep),
    db: AsyncSession = Depends(get_db),
):
    """List user's links with pagination."""
    links, total = await get_user_links(db, user.id, page, page_size)
    total_pages = (total + page_size - 1) // page_size
    return LinkListResponse(
        items=[LinkResponse.model_validate(link) for link in links],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{link_id}", response_model=LinkResponse)
async def get_link(
    link_id: UUID,
    user: User = Depends(get_current_user_dep),
    db: AsyncSession = Depends(get_db),
):
    """Get a single link by ID."""
    link = await get_link_by_id(db, link_id, user.id)
    return LinkResponse.model_validate(link)


@router.get("/{link_id}/analytics", response_model=LinkAnalyticsResponse)
async def get_analytics(
    link_id: UUID,
    start_date: Optional[date] = Query(
        None, description="Inclusive UTC start date (YYYY-MM-DD)"
    ),
    end_date: Optional[date] = Query(
        None, description="Inclusive UTC end date (YYYY-MM-DD)"
    ),
    user: User = Depends(get_current_user_dep),
    db: AsyncSession = Depends(get_db),
):
    """Get owner-only click analytics for a link."""
    link = await get_link_by_id(db, link_id, user.id)
    return await get_link_analytics(db, link, start_date, end_date)


@router.patch("/{link_id}", response_model=LinkResponse)
async def update_link_endpoint(
    link_id: UUID,
    data: LinkUpdateRequest,
    user: User = Depends(get_current_user_dep),
    db: AsyncSession = Depends(get_db),
):
    """Update a link's properties and invalidate cache after DB commit."""
    link = await get_link_by_id(db, link_id, user.id)
    updated_link = await update_link(db, link, data)
    await db.commit()
    await invalidate_redirect(updated_link.code)
    return LinkResponse.model_validate(updated_link)


@router.delete("/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_link_endpoint(
    link_id: UUID,
    user: User = Depends(get_current_user_dep),
    db: AsyncSession = Depends(get_db),
):
    """Delete a link (soft delete) and invalidate cache after DB commit."""
    link = await get_link_by_id(db, link_id, user.id)
    code = link.code
    await delete_link(db, link)
    await db.commit()
    await invalidate_redirect(code)
    return None

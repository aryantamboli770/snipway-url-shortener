from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.user import User
from app.schemas.link import LinkResponse
from app.services.auth_service import require_admin_dep
from app.services.cache_service import invalidate_redirect
from app.services.link_service import admin_disable_link

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/links/{link_id}/disable", response_model=LinkResponse)
async def disable_any_link(
    link_id: UUID,
    _: User = Depends(require_admin_dep),
    db: AsyncSession = Depends(get_db),
):
    """Disable any non-deleted link (admin only) and invalidate cache after DB commit."""
    link = await admin_disable_link(db, link_id)
    await db.commit()
    await invalidate_redirect(link.code)
    return LinkResponse.model_validate(link)

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.user import User
from app.schemas.link import AliasAvailabilityResponse
from app.services.auth_service import get_current_user_dep
from app.services.link_service import check_alias_availability

router = APIRouter(prefix="/api/aliases", tags=["aliases"])


@router.get("/{alias}/available", response_model=AliasAvailabilityResponse)
async def check_alias_available(
    alias: str,
    _: User = Depends(get_current_user_dep),
    db: AsyncSession = Depends(get_db),
):
    """Check if a custom alias is available for use."""
    return await check_alias_availability(db, alias)

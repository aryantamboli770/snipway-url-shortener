import secrets
import string
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppException
from app.models.link import Link
from app.models.user import User
from app.schemas.link import AliasAvailabilityResponse, LinkCreateRequest, LinkUpdateRequest
from app.services.url_service import validate_url

BASE62_CHARS = string.ascii_letters + string.digits
ALLOWED_ALIAS_CHARS = set(BASE62_CHARS + "-_")
CODE_LENGTH = 7
MAX_CODE_GENERATION_RETRIES = 5

RESERVED_ALIASES = {
    "api",
    "admin",
    "analytics",
    "assets",
    "dashboard",
    "docs",
    "health",
    "links",
    "login",
    "openapi",
    "redoc",
    "register",
    "static",
}


def generate_short_code() -> str:
    """Generate a cryptographically secure 7-character base62 code."""
    return "".join(secrets.choice(BASE62_CHARS) for _ in range(CODE_LENGTH))


def validate_custom_alias(alias: str) -> Optional[str]:
    """
    Validate custom alias format and check against reserved words.
    Returns error message if invalid, None if valid.
    """
    if alias.lower() in RESERVED_ALIASES:
        return f"Alias '{alias}' is reserved"

    if not (3 <= len(alias) <= 32):
        return "Alias must be between 3 and 32 characters"

    if any(ch not in ALLOWED_ALIAS_CHARS for ch in alias):
        return "Alias can only contain letters, digits, hyphens, and underscores"

    return None


async def create_link(
    db: AsyncSession,
    user: User,
    data: LinkCreateRequest,
) -> Link:
    """Create a new short link after validating URL, expiry, and per-user quota."""
    is_valid, error = validate_url(data.destination_url)
    if not is_valid:
        raise AppException(status_code=400, code="INVALID_URL", message=error)

    if data.expires_at is not None and data.expires_at <= datetime.now(timezone.utc):
        raise AppException(
            status_code=400,
            code="EXPIRY_IN_PAST",
            message="Expiry date cannot be in the past",
        )

    owner_id = user.id

    if settings.USER_LINK_QUOTA > 0:
        count_result = await db.execute(
            select(func.count(Link.id)).where(
                Link.user_id == owner_id,
                Link.deleted_at.is_(None),
            )
        )
        current_count = int(count_result.scalar_one())
        if current_count >= settings.USER_LINK_QUOTA:
            raise AppException(
                status_code=403,
                code="QUOTA_EXCEEDED",
                message=f"Per-user link quota of {settings.USER_LINK_QUOTA} links exceeded",
            )

    if data.custom_alias is not None:
        alias_error = validate_custom_alias(data.custom_alias)
        if alias_error:
            raise AppException(status_code=400, code="INVALID_ALIAS", message=alias_error)

        link = Link(
            user_id=owner_id,
            code=data.custom_alias,
            destination_url=data.destination_url,
            is_custom=True,
            is_active=True,
            expires_at=data.expires_at,
        )
        try:
            async with db.begin_nested():
                db.add(link)
                await db.flush()
            await db.refresh(link)
            return link
        except IntegrityError as exc:
            raise AppException(
                status_code=409,
                code="ALIAS_EXISTS",
                message=f"Alias '{data.custom_alias}' is already taken",
            ) from exc

    for _ in range(MAX_CODE_GENERATION_RETRIES):
        code = generate_short_code()
        link = Link(
            user_id=owner_id,
            code=code,
            destination_url=data.destination_url,
            is_custom=False,
            is_active=True,
            expires_at=data.expires_at,
        )
        try:
            async with db.begin_nested():
                db.add(link)
                await db.flush()
            await db.refresh(link)
            return link
        except IntegrityError:
            continue

    raise AppException(
        status_code=500,
        code="CODE_GENERATION_FAILED",
        message="Failed to generate unique short code after retries",
    )


async def get_link_by_id(
    db: AsyncSession,
    link_id: UUID,
    user_id: UUID,
) -> Link:
    """Get non-deleted link by ID, ensuring ownership (404 otherwise)."""
    result = await db.execute(
        select(Link).where(
            Link.id == link_id,
            Link.user_id == user_id,
            Link.deleted_at.is_(None),
        )
    )
    link = result.scalar_one_or_none()
    if link is None:
        raise AppException(status_code=404, code="NOT_FOUND", message="Link not found")
    return link


async def get_user_links(
    db: AsyncSession,
    user_id: UUID,
    page: int = 1,
    page_size: int = 20,
) -> tuple[List[Link], int]:
    """Get paginated non-deleted links for a user."""
    count_result = await db.execute(
        select(func.count(Link.id)).where(
            Link.user_id == user_id,
            Link.deleted_at.is_(None),
        )
    )
    total = count_result.scalar_one()

    offset = (page - 1) * page_size
    result = await db.execute(
        select(Link)
        .where(Link.user_id == user_id, Link.deleted_at.is_(None))
        .order_by(Link.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    return list(result.scalars().all()), total


async def update_link(
    db: AsyncSession,
    link: Link,
    data: LinkUpdateRequest,
) -> Link:
    """Update a link's active status or expiry."""
    if data.is_active is not None:
        link.is_active = data.is_active

    if "expires_at" in data.model_fields_set:
        if data.expires_at is not None and data.expires_at <= datetime.now(timezone.utc):
            raise AppException(
                status_code=400,
                code="EXPIRY_IN_PAST",
                message="Expiry date cannot be in the past",
            )
        link.expires_at = data.expires_at

    link.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await db.refresh(link)
    return link


async def delete_link(db: AsyncSession, link: Link) -> None:
    """Soft delete a link while retaining the code to prevent reuse."""
    now = datetime.now(timezone.utc)
    link.deleted_at = now
    link.updated_at = now
    link.is_active = False
    await db.flush()


async def admin_disable_link(db: AsyncSession, link_id: UUID) -> Link:
    """Disable any non-deleted link regardless of owner (admin action)."""
    result = await db.execute(
        select(Link).where(Link.id == link_id, Link.deleted_at.is_(None))
    )
    link = result.scalar_one_or_none()
    if link is None:
        raise AppException(status_code=404, code="NOT_FOUND", message="Link not found")

    link.is_active = False
    link.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await db.refresh(link)
    return link


async def check_alias_availability(
    db: AsyncSession, alias: str
) -> AliasAvailabilityResponse:
    """Check if a custom alias is valid, non-reserved, and unused."""
    if validate_custom_alias(alias) is not None:
        return AliasAvailabilityResponse(available=False, alias=alias)

    result = await db.execute(select(Link.id).where(Link.code == alias))
    existing = result.scalar_one_or_none()
    return AliasAvailabilityResponse(available=existing is None, alias=alias)


async def get_link_by_code(db: AsyncSession, code: str) -> Optional[Link]:
    """Fetch a link by code regardless of active/deleted/expired state."""
    result = await db.execute(select(Link).where(Link.code == code))
    return result.scalar_one_or_none()

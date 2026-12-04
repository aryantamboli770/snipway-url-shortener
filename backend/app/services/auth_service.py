from datetime import timedelta
from typing import Optional
from uuid import UUID

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppException
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    PyJWTError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.db.session import get_db
from app.models.user import User
from app.schemas.user import TokenResponse, UserLoginRequest, UserRegisterRequest


async def register_user(db: AsyncSession, data: UserRegisterRequest) -> User:
    """Register a new user with email and password."""
    email = data.email.lower().strip()

    result = await db.execute(select(User).where(User.email == email))
    if result.scalar_one_or_none() is not None:
        raise AppException(
            status_code=409,
            code="DUPLICATE_EMAIL",
            message="Email already registered",
        )

    user = User(
        email=email,
        password_hash=hash_password(data.password),
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppException(
            status_code=409,
            code="DUPLICATE_EMAIL",
            message="Email already registered",
        ) from exc
    await db.refresh(user)
    return user


async def login_user(db: AsyncSession, data: UserLoginRequest) -> TokenResponse:
    """Authenticate user and return access token."""
    email = data.email.lower().strip()

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is not None:
        password_valid = verify_password(data.password, user.password_hash)
    else:
        # Run real Argon2 verification on a valid dummy hash to keep timing uniform
        verify_password(data.password, DUMMY_PASSWORD_HASH)
        password_valid = False

    if user is None or not password_valid:
        raise AppException(
            status_code=401,
            code="INVALID_CREDENTIALS",
            message="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(
        data={"sub": str(user.id)},
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return TokenResponse(access_token=access_token)


async def get_current_user(db: AsyncSession, token: str) -> User:
    """Validate JWT token and return the corresponding user."""
    try:
        payload = decode_access_token(token)
        user_id_str = payload.get("sub")
        if not user_id_str:
            raise ValueError("Missing subject claim")
        user_id = UUID(user_id_str)
    except (PyJWTError, ValueError, TypeError) as exc:
        raise AppException(
            status_code=401,
            code="INVALID_TOKEN",
            message="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None:
        raise AppException(
            status_code=401,
            code="INVALID_TOKEN",
            message="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


async def get_current_user_dep(
    authorization: Optional[str] = Header(None, alias="Authorization"),
    db: AsyncSession = Depends(get_db),
) -> User:
    """FastAPI dependency to extract and authenticate the Bearer token user."""
    if not authorization or not authorization.startswith("Bearer "):
        raise AppException(
            status_code=401,
            code="UNAUTHORIZED",
            message="Missing or invalid authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization[7:].strip()
    if not token:
        raise AppException(
            status_code=401,
            code="UNAUTHORIZED",
            message="Missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await get_current_user(db, token)


async def require_admin_dep(
    user: User = Depends(get_current_user_dep),
) -> User:
    """FastAPI dependency requiring an authenticated admin user."""
    if not user.is_admin:
        raise AppException(
            status_code=403,
            code="FORBIDDEN",
            message="Admin privileges required",
        )
    return user

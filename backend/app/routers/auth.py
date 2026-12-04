from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.user import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.services.auth_service import get_current_user_dep, login_user, register_user
from app.services.rate_limit_service import enforce_rate_limit, get_client_ip

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    request: Request,
    data: UserRegisterRequest,
    db: AsyncSession = Depends(get_db),
):
    """Register a new user."""
    await enforce_rate_limit(
        "register",
        get_client_ip(request),
        settings.RATE_LIMIT_REGISTER_PER_MINUTE,
    )
    user = await register_user(db, data)
    return UserResponse.model_validate(user)


@router.post("/login", response_model=TokenResponse)
async def login(
    request: Request,
    data: UserLoginRequest,
    db: AsyncSession = Depends(get_db),
):
    """Login and get access token."""
    await enforce_rate_limit(
        "login",
        get_client_ip(request),
        settings.RATE_LIMIT_LOGIN_PER_MINUTE,
    )
    return await login_user(db, data)


@router.get("/me", response_model=UserResponse)
async def me(
    user: User = Depends(get_current_user_dep),
):
    """Get current user information."""
    return UserResponse.model_validate(user)

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.services.cache_service import ping_cache

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)):
    """Check database and Valkey cache connectivity."""
    cache_ok = await ping_cache()
    cache_status = "connected" if cache_ok else "disconnected"
    try:
        await db.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "database": "connected",
            "cache": cache_status,
        }
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "error",
                "database": "disconnected",
                "cache": cache_status,
            },
        )


@router.get("/config")
async def public_config():
    """Return non-sensitive public frontend runtime configuration."""
    return {
        "app_name": settings.APP_NAME,
        "public_base_url": settings.PUBLIC_BASE_URL.rstrip("/"),
    }

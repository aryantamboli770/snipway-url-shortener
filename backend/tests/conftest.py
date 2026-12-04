import os
from typing import AsyncGenerator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Set test environment before importing app
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgrespassword@localhost:5432/url_shortener_test",
)
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ.setdefault("TEST_VALKEY_URL", "redis://localhost:6379/1")
os.environ["VALKEY_URL"] = os.environ["TEST_VALKEY_URL"]
os.environ["JWT_SECRET_KEY"] = "test_secret_key_minimum_32_characters_long_for_testing"
os.environ["IP_HASH_SECRET"] = "test_ip_hash_secret_minimum_32_characters_long_testing"
os.environ["SHORT_DOMAIN"] = "http://testserver"

from app.core.security import create_access_token  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import click, link, user  # noqa: E402, F401
from app.services.auth_service import hash_password  # noqa: E402
from app.services.cache_service import (  # noqa: E402
    close_valkey,
    create_valkey_client,
    get_valkey_client,
    set_valkey_client,
)

test_engine = create_async_engine(
    os.environ["TEST_DATABASE_URL"],
    echo=False,
    poolclass=NullPool,
)

TestAsyncSessionLocal = async_sessionmaker(
    test_engine, class_=AsyncSession, expire_on_commit=False
)


async def get_test_db() -> AsyncGenerator[AsyncSession, None]:
    """Override get_db dependency for tests."""
    async with TestAsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


app.dependency_overrides[get_db] = get_test_db


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_database():
    """Recreate test database schema once per test session."""
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await close_valkey()
    await test_engine.dispose()


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Truncate DB tables and flush test Valkey DB before each test."""
    set_valkey_client(create_valkey_client(os.environ["TEST_VALKEY_URL"]))
    client = get_valkey_client()
    await client.flushdb()

    async with test_engine.begin() as conn:
        await conn.execute(
            text("TRUNCATE TABLE clicks, links, users RESTART IDENTITY CASCADE")
        )

    async with TestAsyncSessionLocal() as session:
        yield session

    await close_valkey()


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    """Create async HTTP test client."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest_asyncio.fixture
async def test_user(db_session: AsyncSession) -> user.User:
    """Create and commit primary test user."""
    u = user.User(
        email="test@example.com",
        password_hash=hash_password("password123"),
    )
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def test_user2(db_session: AsyncSession) -> user.User:
    """Create and commit secondary test user."""
    u = user.User(
        email="test2@example.com",
        password_hash=hash_password("password123"),
    )
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def admin_user(db_session: AsyncSession) -> user.User:
    """Create and commit an admin user."""
    u = user.User(
        email="admin@example.com",
        password_hash=hash_password("adminpassword123"),
        is_admin=True,
    )
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def auth_headers(test_user: user.User) -> dict:
    """Authorization headers for primary test user."""
    token = create_access_token(data={"sub": str(test_user.id)})
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def auth_headers2(test_user2: user.User) -> dict:
    """Authorization headers for secondary test user."""
    token = create_access_token(data={"sub": str(test_user2.id)})
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def admin_headers(admin_user: user.User) -> dict:
    """Authorization headers for admin user."""
    token = create_access_token(data={"sub": str(admin_user.id)})
    return {"Authorization": f"Bearer {token}"}

import time
from datetime import timedelta

import jwt
import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.security import create_access_token


class TestAuthRegister:
    async def test_register_success(self, client: AsyncClient, db_session):
        response = await client.post(
            "/api/auth/register",
            json={"email": "newuser@example.com", "password": "password123"},
        )
        assert response.status_code == 201
        data = response.json()
        assert "id" in data
        assert data["email"] == "newuser@example.com"
        assert data["is_admin"] is False
        assert "created_at" in data
        assert "password" not in data
        assert "password_hash" not in data

    async def test_register_lowercases_email(self, client: AsyncClient, db_session):
        response = await client.post(
            "/api/auth/register",
            json={"email": "MixedCase@Example.COM", "password": "password123"},
        )
        assert response.status_code == 201
        assert response.json()["email"] == "mixedcase@example.com"

    async def test_register_duplicate_email(self, client: AsyncClient, test_user):
        response = await client.post(
            "/api/auth/register",
            json={"email": "TEST@example.com", "password": "password123"},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "DUPLICATE_EMAIL"

    async def test_register_invalid_email(self, client: AsyncClient, db_session):
        response = await client.post(
            "/api/auth/register",
            json={"email": "not-an-email", "password": "password123"},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    async def test_register_short_password(self, client: AsyncClient, db_session):
        response = await client.post(
            "/api/auth/register",
            json={"email": "user@example.com", "password": "short"},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    async def test_register_long_password(self, client: AsyncClient, db_session):
        response = await client.post(
            "/api/auth/register",
            json={"email": "user@example.com", "password": "a" * 129},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"


class TestAuthLogin:
    async def test_login_success(self, client: AsyncClient, test_user):
        response = await client.post(
            "/api/auth/login",
            json={"email": "test@example.com", "password": "password123"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    async def test_login_wrong_password_and_unknown_email_identical_error(
        self, client: AsyncClient, test_user
    ):
        wrong_pw = await client.post(
            "/api/auth/login",
            json={"email": "test@example.com", "password": "wrongpassword"},
        )
        unknown_email = await client.post(
            "/api/auth/login",
            json={"email": "nonexistent@example.com", "password": "password123"},
        )
        assert wrong_pw.status_code == 401
        assert unknown_email.status_code == 401
        assert wrong_pw.json() == unknown_email.json()
        assert wrong_pw.json()["error"]["code"] == "INVALID_CREDENTIALS"

    async def test_login_case_insensitive_email(self, client: AsyncClient, test_user):
        response = await client.post(
            "/api/auth/login",
            json={"email": "TEST@EXAMPLE.COM", "password": "password123"},
        )
        assert response.status_code == 200


class TestAuthMe:
    async def test_me_success(self, client: AsyncClient, auth_headers: dict):
        response = await client.get("/api/auth/me", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["email"] == "test@example.com"
        assert data["is_admin"] is False

    async def test_me_invalid_token(self, client: AsyncClient, db_session):
        response = await client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer invalid.token.here"},
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_TOKEN"

    async def test_me_missing_auth(self, client: AsyncClient, db_session):
        response = await client.get("/api/auth/me")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"

    async def test_me_malformed_auth_scheme(self, client: AsyncClient, db_session):
        response = await client.get(
            "/api/auth/me",
            headers={"Authorization": "Basic abcdef"},
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"

    async def test_me_tampered_token(self, client: AsyncClient, test_user):
        payload = {"sub": str(test_user.id), "exp": int(time.time()) + 3600}
        tampered_token = jwt.encode(
            payload, "different_secret_at_least_32_characters", algorithm="HS256"
        )
        response = await client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {tampered_token}"},
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_TOKEN"

    async def test_me_expired_token(self, client: AsyncClient, test_user):
        expired_token = create_access_token(
            data={"sub": str(test_user.id)},
            expires_delta=timedelta(seconds=-10),
        )
        response = await client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_TOKEN"


class TestJwtConfigValidation:
    def test_short_jwt_secret_rejected(self):
        with pytest.raises(ValidationError):
            Settings(
                JWT_SECRET_KEY="too_short_secret",
                IP_HASH_SECRET="valid_ip_hash_secret_at_least_32_chars",
            )

    def test_short_ip_hash_secret_rejected(self):
        with pytest.raises(ValidationError):
            Settings(
                JWT_SECRET_KEY="valid_jwt_secret_at_least_32_characters",
                IP_HASH_SECRET="short",
            )

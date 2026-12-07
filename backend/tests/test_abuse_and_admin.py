import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.user import User
from app.services.auth_service import hash_password

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _cli_test_env() -> dict[str, str]:
    """Build subprocess env pointing strictly at the test database (never dev DB)."""
    env = os.environ.copy()
    test_db_url = os.environ["TEST_DATABASE_URL"]
    assert "test" in test_db_url
    env["ENVIRONMENT"] = "test"
    env["DATABASE_URL"] = test_db_url
    env["TEST_DATABASE_URL"] = test_db_url
    env["VALKEY_URL"] = os.environ["TEST_VALKEY_URL"]
    env["JWT_SECRET_KEY"] = os.environ["JWT_SECRET_KEY"]
    env["IP_HASH_SECRET"] = os.environ["IP_HASH_SECRET"]
    return env


class TestAbuseProtection:
    @pytest.mark.parametrize(
        "blocked_url",
        [
            "https://malware.test/payload",
            "https://sub.malware.test/x",
            "http://phishing.test/login",
            "https://evil.example/",
        ],
    )
    async def test_domain_blocklist_rejected(
        self, client: AsyncClient, auth_headers: dict, blocked_url: str
    ):
        resp = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": blocked_url},
        )
        assert resp.status_code == 400
        assert resp.json()["error"]["code"] == "INVALID_URL"

    async def test_per_user_link_quota_enforced_and_freed_on_delete(
        self, client: AsyncClient, auth_headers: dict, monkeypatch
    ):
        monkeypatch.setattr(settings, "USER_LINK_QUOTA", 2)

        first = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/1"},
        )
        second = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/2"},
        )
        assert first.status_code == 201
        assert second.status_code == 201

        third = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/3"},
        )
        assert third.status_code == 403
        assert third.json()["error"]["code"] == "QUOTA_EXCEEDED"

        del_resp = await client.delete(
            f"/api/links/{first.json()['id']}", headers=auth_headers
        )
        assert del_resp.status_code == 204

        fourth = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/4"},
        )
        assert fourth.status_code == 201


class TestAdminControls:
    async def test_admin_disable_permissions_and_effect(
        self,
        client: AsyncClient,
        auth_headers: dict,
        auth_headers2: dict,
        admin_headers: dict,
    ):
        created = await client.post(
            "/api/links",
            headers=auth_headers,
            json={"destination_url": "https://example.com/abuse", "custom_alias": "abuse-link"},
        )
        assert created.status_code == 201
        link_id = created.json()["id"]

        unauth = await client.post(f"/api/admin/links/{link_id}/disable")
        assert unauth.status_code == 401

        non_admin = await client.post(
            f"/api/admin/links/{link_id}/disable", headers=auth_headers2
        )
        assert non_admin.status_code == 403
        assert non_admin.json()["error"]["code"] == "FORBIDDEN"

        disabled = await client.post(
            f"/api/admin/links/{link_id}/disable", headers=admin_headers
        )
        assert disabled.status_code == 200
        assert disabled.json()["is_active"] is False

        redir = await client.get("/abuse-link", follow_redirects=False)
        assert redir.status_code == 410

        missing = await client.post(
            f"/api/admin/links/{uuid4()}/disable", headers=admin_headers
        )
        assert missing.status_code == 404


class TestAdminCliSubprocess:
    async def test_cli_create_admin_and_promote_admin_in_subprocess(
        self, client: AsyncClient, db_session: AsyncSession
    ):
        env = _cli_test_env()

        # 1. Run create-admin in a separate subprocess with password via stdin (never CLI args)
        create_proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.cli",
                "create-admin",
                "--email",
                "SubAdmin@Example.com",
            ],
            cwd=BACKEND_DIR,
            env=env,
            input="StrongAdminPass123!\n",
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert create_proc.returncode == 0, (
            f"create-admin failed:\nstdout={create_proc.stdout}\nstderr={create_proc.stderr}"
        )
        assert "Created admin user: subadmin@example.com" in create_proc.stdout

        created_user = (
            await db_session.execute(
                select(User).where(User.email == "subadmin@example.com")
            )
        ).scalar_one_or_none()
        assert created_user is not None
        assert created_user.is_admin is True

        # Verify the CLI-created admin can log in and hit /api/auth/me
        login_resp = await client.post(
            "/api/auth/login",
            json={"email": "subadmin@example.com", "password": "StrongAdminPass123!"},
        )
        assert login_resp.status_code == 200

        # 2. Seed a regular user and promote via separate subprocess
        regular = User(
            email="regular-cli@example.com",
            password_hash=hash_password("RegularPass123!"),
            is_admin=False,
        )
        db_session.add(regular)
        await db_session.commit()

        promote_proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.cli",
                "promote-admin",
                "--email",
                "regular-cli@example.com",
            ],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert promote_proc.returncode == 0, (
            f"promote-admin failed:\nstdout={promote_proc.stdout}\nstderr={promote_proc.stderr}"
        )
        assert "Promoted user to admin: regular-cli@example.com" in promote_proc.stdout

        await db_session.refresh(regular)
        assert regular.is_admin is True

    async def test_cli_subprocess_error_cases(self, db_session: AsyncSession, test_user):
        env = _cli_test_env()

        # Duplicate email fails cleanly with non-zero exit
        dup_proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.cli",
                "create-admin",
                "--email",
                test_user.email,
            ],
            cwd=BACKEND_DIR,
            env=env,
            input="StrongAdminPass123!\n",
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert dup_proc.returncode == 1
        assert "already exists" in dup_proc.stderr

        # Short password fails cleanly
        short_proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.cli",
                "create-admin",
                "--email",
                "shortpw@example.com",
            ],
            cwd=BACKEND_DIR,
            env=env,
            input="short\n",
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert short_proc.returncode == 1
        assert "Password must be between 8 and 128 characters" in short_proc.stderr

        # Promote unknown user fails cleanly
        unknown_proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.cli",
                "promote-admin",
                "--email",
                "missing-user@example.com",
            ],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert unknown_proc.returncode == 1
        assert "not found" in unknown_proc.stderr

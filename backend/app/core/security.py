from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import jwt
from jwt.exceptions import PyJWTError  # noqa: F401 - re-exported for callers
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import settings

# Initialize pwdlib with Argon2
password_hash_context = PasswordHash((Argon2Hasher(),))

# Valid precomputed Argon2id hash used for constant-time verification when an email is unknown
DUMMY_PASSWORD_HASH = password_hash_context.hash("constant-time-dummy-password-verification")


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2."""
    return password_hash_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against an Argon2 hash."""
    return password_hash_context.verify(plain_password, hashed_password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a signed JWT token with algorithm pinned to HS256."""
    to_encode = data.copy()
    now = datetime.now(timezone.utc)

    if expires_delta is not None:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode.update({
        "exp": expire,
        "iat": now,
    })

    return jwt.encode(
        to_encode,
        settings.JWT_SECRET_KEY,
        algorithm="HS256",
    )


def decode_access_token(token: str) -> Dict[str, Any]:
    """
    Decode and verify a JWT token with algorithm explicitly pinned to HS256.
    Raises PyJWTError on invalid or expired token.
    """
    return jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=["HS256"],
    )

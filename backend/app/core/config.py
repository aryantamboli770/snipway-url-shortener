import json
from typing import Annotated, List, Union
from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "Snipway — URL Shortener & Analytics Engine"
    ENVIRONMENT: str = "development"

    # Database
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgrespassword@localhost:5432/url_shortener"
    TEST_DATABASE_URL: str = "postgresql+psycopg://postgres:postgrespassword@localhost:5432/url_shortener_test"

    # Valkey cache
    VALKEY_URL: str = "redis://localhost:6379/0"
    TEST_VALKEY_URL: str = "redis://localhost:6379/1"
    VALKEY_TIMEOUT_SECONDS: float = 0.5

    # Security Secrets
    JWT_SECRET_KEY: str
    IP_HASH_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Shortener & Proxy settings
    SHORT_DOMAIN: str = "http://localhost:8000"
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    CORS_ORIGINS: Annotated[List[str], NoDecode] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8000",
        "http://localhost:8080",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8000",
        "http://127.0.0.1:8080",
    ]
    TRUST_PROXY_HEADERS: bool = False
    TRUSTED_PROXY_CIDRS: Annotated[List[str], NoDecode] = ["127.0.0.1/32"]

    # Caching, Analytics & Abuse Protection
    CACHE_TTL_SECONDS: int = 300
    CLICK_DEDUPE_SECONDS: int = 60
    USER_LINK_QUOTA: int = 100
    BLOCKED_DOMAINS: Annotated[List[str], NoDecode] = [
        "malware.test",
        "phishing.test",
        "evil.example",
    ]

    # Rate limits (per 60-second window)
    RATE_LIMIT_REGISTER_PER_MINUTE: int = 10
    RATE_LIMIT_LOGIN_PER_MINUTE: int = 10
    RATE_LIMIT_CREATE_PER_MINUTE: int = 30
    RATE_LIMIT_REDIRECT_PER_MINUTE: int = 120

    @field_validator("JWT_SECRET_KEY", "IP_HASH_SECRET")
    @classmethod
    def validate_secret_length(cls, v: str, info) -> str:
        if not v or len(v.strip()) < 32:
            raise ValueError(
                f"{info.field_name} must be provided and must be at least 32 characters long"
            )
        return v.strip()

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def validate_jwt_algorithm(cls, v: str) -> str:
        if v != "HS256":
            raise ValueError("JWT_ALGORITHM must be HS256")
        return v

    @field_validator("CORS_ORIGINS", "BLOCKED_DOMAINS", "TRUSTED_PROXY_CIDRS", mode="before")
    @classmethod
    def parse_string_list(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str):
            stripped = v.strip()
            if not stripped:
                return []
            if stripped.startswith("[") and stripped.endswith("]"):
                return json.loads(stripped)
            return [i.strip() for i in stripped.split(",") if i.strip()]
        return v


settings = Settings()

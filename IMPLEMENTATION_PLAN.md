# Implementation Plan - URL Shortener Backend Core

## File Tree

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py                 # FastAPI app, lifespan, middleware, exception handlers
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py           # Pydantic settings from env
│   │   ├── security.py         # Argon2, JWT, password validation
│   │   ├── exceptions.py       # Custom exceptions & handlers
│   │   └── url_validator.py    # URL validation logic
│   ├── db/
│   │   ├── __init__.py
│   │   ├── session.py          # SQLAlchemy engine, session, get_db
│   │   └── base.py             # Declarative base
│   ├── models/
│   │   ├── __init__.py
│   │   ├── user.py             # User model
│   │   └── link.py             # Link model
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── user.py             # User schemas (register, login, me)
│   │   ├── link.py             # Link schemas (create, update, response)
│   │   └── common.py           # Error response, pagination
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── health.py           # GET /api/health
│   │   ├── auth.py             # /api/auth/*
│   │   ├── links.py            # /api/links/*
│   │   ├── aliases.py          # /api/aliases/{alias}/available
│   │   └── redirect.py         # GET /{code}
│   ├── services/
│   │   ├── __init__.py
│   │   ├── auth_service.py     # Register, login, get_current_user
│   │   ├── link_service.py     # Link CRUD, code generation, alias check
│   │   └── url_service.py      # URL validation
│   └── middleware/
│       ├── __init__.py
│       └── logging.py          # Request logging (no secrets)
├── alembic/
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
├── tests/
│   ├── __init__.py
│   ├── conftest.py             # Test DB, fixtures, async client
│   ├── test_auth.py
│   ├── test_links.py
│   ├── test_aliases.py
│   ├── test_redirect.py
│   ├── test_url_validation.py
│   └── test_concurrent.py
├── requirements.txt
├── .env.example
└── pytest.ini
docker-compose.yml
.gitignore
README.md
docs/
└── DECISIONS.md
```

## Database Schema (Alembic Migration)

### users table
```sql
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    is_admin BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_users_email ON users(email);
```

### links table
```sql
CREATE TABLE links (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code VARCHAR(7) UNIQUE NOT NULL,
    destination_url TEXT NOT NULL,
    is_custom BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    expires_at TIMESTAMPTZ,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX ix_links_user_created ON links(user_id, created_at DESC);
CREATE INDEX ix_links_code ON links(code);  -- Unique constraint creates this automatically
```

## API Endpoints Summary

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | /api/health | No | DB connectivity check |
| POST | /api/auth/register | No | Register user |
| POST | /api/auth/login | No | Login, returns JWT |
| GET | /api/auth/me | Yes | Current user info |
| POST | /api/links | Yes | Create short link |
| GET | /api/links | Yes | List own links (paginated) |
| GET | /api/links/{id} | Yes | Get single link |
| PATCH | /api/links/{id} | Yes | Update link |
| DELETE | /api/links/{id} | Yes | Delete link (soft) |
| GET | /api/aliases/{alias}/available | Yes | Check alias availability |
| GET | /{code} | No | Public redirect |

## Dependencies with Licenses

| Package | Version | License | Purpose |
|---------|---------|---------|---------|
| fastapi | 0.112.0 | MIT | Web framework |
| uvicorn[standard] | 0.30.6 | BSD-3-Clause | ASGI server |
| pydantic | 2.8.2 | MIT | Data validation |
| pydantic-settings | 2.3.3 | MIT | Settings management |
| sqlalchemy | 2.0.31 | MIT | ORM |
| alembic | 1.13.1 | MIT | Migrations |
| psycopg[binary] | 3.1.18 | LGPL-3.0-or-later | PostgreSQL driver |
| python-jose[cryptography] | 3.3.0 | MIT | JWT |
| pwdlib[argon2] | 1.1.1 | MIT | Argon2 password hashing |
| python-multipart | 0.0.9 | MIT | Form data |
| email-validator | 2.1.0 | MIT | Email validation |
| pytest | 7.4.3 | MIT | Testing |
| pytest-asyncio | 0.23.3 | Apache-2.0 | Async testing |
| httpx | 0.27.0 | BSD-3-Clause | Async HTTP client for tests |
| faker | 25.1.0 | MIT | Test data generation |
| python-dotenv | 1.0.1 | BSD-3-Clause | Load .env files |

**Note**: All licenses are permissive (MIT, BSD, Apache) or LGPL for psycopg which is acceptable as a dynamic library dependency. No GPL/AGPL.

## Key Implementation Decisions (to document in DECISIONS.md)

1. **Why 7-char base62 codes?** 62^7 = 3.5 trillion combinations, negligible collision probability with retry logic.
2. **Why 302 not 301?** 301 is cached aggressively by browsers; 302 allows link disable/expiry to work.
3. **Why soft delete?** Prevents code reuse attacks - old shared links can't be hijacked.
4. **Why same error for unknown email/wrong password?** Prevents user enumeration.
5. **Why 404 not 403 for other users' links?** Prevents information leakage about link existence.
6. **Why not fetch destination URLs?** SSRF risk, performance, and reliability concerns.
7. **Why reject private/reserved IPs?** SSRF protection for internal services.
8. **Why JWT HS256 with pinned algorithm?** Prevents algorithm confusion attacks.
9. **Why require 32-char minimum secret?** Brute-force resistance for HS256.
10. **Why explicit CORS allow-list?** Security - prevents wildcard origin attacks.
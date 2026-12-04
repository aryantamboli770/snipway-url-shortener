# Project Rules - URL Shortener & Analytics Engine

## 3-Step Plan
1. **Backend Core** (this step) - FastAPI, PostgreSQL, Auth, Links CRUD, Redirect
2. **Valkey caching, click tracking, analytics, rate limiting, abuse protection**
3. **Frontend, Docker for the full app, documentation**

## Rules
- No hardcoded secrets, TODOs, placeholders, mock features or fake data.
- Stable, maintained, non-deprecated libraries. No GPL/AGPL. Pin versions.
- No unnecessary abstractions. No repository/factory layers without a clear need.
- Never claim something works or a test passed unless you ran it. Show command and output.
- Explain WHY for each important decision in docs/DECISIONS.md.
- If something cannot be done properly, tell me. Do not silently skip it.
- Ask before running destructive commands.

## Stack
- Python 3.12
- FastAPI
- Uvicorn
- Pydantic v2 + pydantic-settings
- PostgreSQL 16
- SQLAlchemy 2.x
- Alembic
- psycopg 3
- PyJWT
- pwdlib[argon2]
- pytest
- httpx
- docker-compose for local PostgreSQL only (Valkey is added in step 2)

## Structure
```
backend/
  app/
    main.py
    core/
    db/
    models/
    schemas/
    routers/
    services/       # auth_service.py, link_service.py, url_service.py (single URL validator)
  alembic/
  tests/
  requirements.txt
  .env.example
docker-compose.yml
.gitignore
README.md
docs/DECISIONS.md
```

## Database Schema

### users
- id (UUID, primary key)
- email (unique, lowercased)
- password_hash
- is_admin (default false)
- created_at (timezone-aware UTC)

### links
- id (UUID, primary key)
- user_id (FK to users.id)
- code (unique, VARCHAR(32): 7-char base62 generated or 3-32 char custom alias)
- destination_url
- is_custom (boolean)
- is_active (boolean)
- expires_at (nullable, timezone-aware UTC)
- deleted_at (nullable, timezone-aware UTC) - soft delete
- created_at (timezone-aware UTC)
- updated_at (timezone-aware UTC)
- Index on (user_id, created_at) for listing user's links
- Note: no extra indexes on `links.code` or `users.email`; PostgreSQL `UNIQUE` constraints already create unique indexes.

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/health | Check DB connectivity |
| POST | /api/auth/register | Register new user |
| POST | /api/auth/login | Login, returns access token |
| GET | /api/auth/me | Get current user info |
| POST | /api/links | Create short link (body: destination_url, custom_alias?, expires_at?) |
| GET | /api/links | Paginated list of own links |
| GET | /api/links/{id} | Get single link |
| PATCH | /api/links/{id} | Update link (is_active, expires_at) |
| DELETE | /api/links/{id} | Delete link (204) |
| GET | /api/aliases/{alias}/available | Check if alias available (authenticated) |
| GET | /{code} | Public redirect |

## Requirements Detail

### Auth
- Argon2 hashing, password length 8 to 128
- JWT HS256, algorithm pinned on decode, expiry set, secret from env
- App refuses to start if secret missing or < 32 characters
- Same login error for unknown email and wrong password
- Another user's link returns 404, not 403

### Short Codes
- 7-character base62 using `secrets`
- On unique violation, retry up to 5 times, then fail cleanly

### Custom Aliases
- 3 to 32 characters: letters, digits, hyphen, underscore (case-sensitive)
- Reserved (case-insensitive): api, admin, health, docs, redoc, openapi, login, register, static, assets
- DB unique constraint is source of truth
- Concurrent duplicates give one 201 and the rest 409, never 500

### URL Validation
- Max 2048 characters
- Only http and https schemes
- One URL validator only: `services/url_service.py`
- Reject: javascript/data/file and other schemes, embedded credentials, control characters, whitespace in host, localhost, .local, private, loopback, link-local and reserved IPs (IPv4 and IPv6, including decimal/hex/octal forms), and own short domain (redirect loops)
- Never fetch the destination URL
- Document: because we never fetch destination URLs, rejecting private IPs is client-side link-hygiene protection (not SSRF protection today), and public hostnames resolving to private IPs are not detected without DNS resolution

### Redirect
- 302 (not 301) so disabling and later click counting keep working
- 404 unknown or deleted
- 410 disabled or expired
- Redirect only to stored URL, never from query params or headers

### Errors and Config
- One JSON shape: {"error": {"code": "...", "message": "..."}}
- Including validation errors
- No stack traces or DB details in responses
- No passwords or tokens in logs
- All config from env
- CORS from explicit allow-list, not "*"
- PostgreSQL bound to 127.0.0.1 in docker-compose

## Tests (real PostgreSQL, separate test database, not SQLite)
- Register, duplicate email, login success and failure, expired and tampered token
- Link CRUD; user B cannot read, change or delete user A's link
- Duplicate alias, reserved alias, 20 concurrent requests for the same alias
- Code collision retry
- Each rejected URL type, plus valid ones
- Past expiry rejected on create; expired, disabled, deleted and unknown redirects
- Empty link list and pagination limits

## Definition of Done
- Migrations apply on an empty database
- All tests pass, with real output shown
- README lets a fresh developer set up and run it
- Report: files created, run commands labelled by where to run them, curl examples, bugs found and fixed, known limitations
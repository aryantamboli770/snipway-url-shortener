# URL Shortener & Analytics Engine (Step 1: Backend Core)

A production-structured URL shortener backend built with FastAPI, SQLAlchemy 2.x (async), Alembic, PostgreSQL 16, Argon2 password hashing, and PyJWT.

> **Status:** Step 1 (Backend Core) is complete. Caching/analytics/rate-limiting (Step 2) and Frontend/Full-Docker/Full-Docs (Step 3) are planned next.

---

## Tech Stack (Step 1)

- **Python:** 3.12
- **API Framework:** FastAPI + Uvicorn
- **Validation & Settings:** Pydantic v2 + `pydantic-settings`
- **Database & Migrations:** PostgreSQL 16 + SQLAlchemy 2.x (async) + `psycopg` 3 (`LGPL-3.0-or-later`) + Alembic
- **Security:** `pwdlib[argon2]` + `PyJWT` (`HS256`, minimum 32-char secret)
- **Testing:** `pytest` + `pytest-asyncio` + `httpx`

---

## Quick Setup (Fresh Machine)

### 1. Start PostgreSQL (run from repository root)

```bash
docker compose up -d
```

PostgreSQL listens on `127.0.0.1:5432` (`user=postgres`, `password=postgrespassword`, `db=url_shortener`).

### 2. Create Python 3.12 Environment & Install Dependencies (run from `backend/`)

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

*(If using `uv`: `uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r requirements.txt`)*

### 3. Configure Environment Variables (run from `backend/`)

```bash
cp .env.example .env
```

Edit `.env` and replace `JWT_SECRET_KEY` with a random secret at least 32 characters long (for example, `python -c "import secrets; print(secrets.token_urlsafe(32))"`).

### 4. Apply Database Migrations (run from `backend/`)

```bash
alembic upgrade head
```

### 5. Run the API Server (run from `backend/`)

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

---

## Running Tests (Real PostgreSQL, Separate Test DB)

Create the test database once (run from repository root):

```bash
docker exec url_shortener_db psql -U postgres -c "CREATE DATABASE url_shortener_test;"
```

Run the test suite (run from `backend/`):

```bash
pytest -v
```

---

## Example `curl` Workflow

```bash
# 1. Health check
curl -s http://127.0.0.1:8000/api/health

# 2. Register user
curl -s -X POST http://127.0.0.1:8000/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"student@example.com","password":"strongpassword123"}'

# 3. Login & capture token
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"student@example.com","password":"strongpassword123"}' \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])")

# 4. Create custom short link
curl -s -X POST http://127.0.0.1:8000/api/links \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"destination_url":"https://example.com/docs","custom_alias":"my-docs"}'

# 5. Follow redirect (302)
curl -i http://127.0.0.1:8000/my-docs
```

---

## Known Limitations (Step 1)

- Destination URLs are never fetched by the server; blocking private/reserved IP literals prevents client-side redirects to local services rather than server-side SSRF. Public hostnames whose DNS records resolve to private IPs are not detected without live DNS resolution.
- Caching, click analytics, rate limiting, domain blocklists, quotas, and admin controls are deferred to Step 2.
- Frontend UI and full-stack containerization are deferred to Step 3.

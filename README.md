# URL Shortener & Analytics Engine (Step 2: Caching, Analytics & Abuse Protection)

A production-structured URL shortener and privacy-preserving analytics engine built with FastAPI, SQLAlchemy 2.x (async), Alembic, PostgreSQL 16, Valkey (Redis-compatible, BSD-3-Clause), Argon2, and PyJWT.

> **Status:** Step 1 (Backend Core) and Step 2 (Valkey Caching, Click Analytics, Rate Limiting, Quotas & Admin Controls) are complete. Frontend UI, full-app Dockerfiles, and extended documentation will be completed in Step 3.

---

## Tech Stack (Steps 1–2)

- **Python:** 3.12
- **API Framework:** FastAPI + Uvicorn
- **Validation & Settings:** Pydantic v2 + `pydantic-settings`
- **Database & Migrations:** PostgreSQL 16 + SQLAlchemy 2.x (async) + `psycopg` 3 (`LGPL-3.0-or-later`) + Alembic
- **Cache & Rate Limiting:** Valkey 8 (`BSD-3-Clause`) + `redis-py` (`MIT`)
- **Security:** `pwdlib[argon2]` + `PyJWT` (`HS256`, minimum 32-char secret) + HMAC-SHA256 keyed daily IP hashing
- **Testing:** `pytest` + `pytest-asyncio` + `httpx`

---

## Quick Setup (Fresh Machine)

### 1. Start PostgreSQL and Valkey (run from repository root)

```bash
docker compose up -d
```

- PostgreSQL listens on `127.0.0.1:5432` (`user=postgres`, `password=postgrespassword`, `db=url_shortener`).
- Valkey listens on `127.0.0.1:6379`.

### 2. Create Python 3.12 Environment & Install Dependencies (run from `backend/`)

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

*(If using `uv`: `uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r requirements.txt`)*

### 3. Create `backend/.env` and Set Both Secrets (REQUIRED before Alembic or Uvicorn)

> **Important:** The application refuses to start (and `alembic` will fail to load settings) if `backend/.env` is missing or either `JWT_SECRET_KEY` or `IP_HASH_SECRET` is shorter than 32 characters.

Run inside `backend/`:

```bash
cp .env.example .env
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(32)); print('IP_HASH_SECRET=' + secrets.token_urlsafe(32))"
```

Paste the two generated lines into `backend/.env`, replacing the placeholder values for `JWT_SECRET_KEY` and `IP_HASH_SECRET`.

### 4. Apply Database Migrations (run from `backend/`)

```bash
alembic upgrade head
```

### 5. Create an Admin User (optional, run from `backend/`)

Admin accounts are never hardcoded or seeded automatically. Create or promote one via the CLI:

```bash
# Create a new admin user (prompts securely if --password is omitted)
python -m app.cli create-admin --email admin@example.com

# Or promote an already-registered user
python -m app.cli promote-admin --email user@example.com
```

### 6. Run the API Server (run from `backend/`)

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

---

## Running Tests (Real PostgreSQL + Real Valkey)

Create the separate test database once (run from repository root):

```bash
docker exec url_shortener_db psql -U postgres -c "CREATE DATABASE url_shortener_test;"
```

Run the test suite (run from `backend/`):

```bash
pytest -v
```

*(Tests use `url_shortener_test` in PostgreSQL and Valkey DB `/1`, leaving your development data in `url_shortener` and Valkey DB `/0` untouched.)*

---

## Example `curl` Workflow

```bash
# 1. Health check (reports database and cache status)
curl -s http://127.0.0.1:8000/api/health

# 2. Register & login
curl -s -X POST http://127.0.0.1:8000/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"student@example.com","password":"strongpassword123"}'

TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"student@example.com","password":"strongpassword123"}' \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])")

# 3. Create short link & inspect ID/code
LINK_JSON=$(curl -s -X POST http://127.0.0.1:8000/api/links \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"destination_url":"https://example.com/docs","custom_alias":"my-docs"}')
echo "$LINK_JSON"
LINK_ID=$(echo "$LINK_JSON" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])")

# 4. Trigger redirect (302)
curl -i http://127.0.0.1:8000/my-docs

# 5. View owner-only analytics (UTC dates, inclusive end_date)
curl -s "http://127.0.0.1:8000/api/links/$LINK_ID/analytics?start_date=2026-12-01&end_date=2026-12-31" \
  -H "Authorization: Bearer $TOKEN"

# 6. Admin disable any link (requires admin token)
curl -s -X POST "http://127.0.0.1:8000/api/admin/links/$LINK_ID/disable" \
  -H "Authorization: Bearer $ADMIN_TOKEN"
```

---

## Known Limitations

- **No destination URL fetching:** Destination URLs are never fetched by the server. Rejecting private/reserved IP literals prevents client-side redirects into visitors' local services rather than server-side SSRF today. Public hostnames whose DNS records resolve to private IPs are not detected.
- **Valkey fail-open rate limiting:** If Valkey is down, redirects and auth continue working (fail-open availability), which **also removes login brute-force and endpoint rate-limit protection while Valkey is unavailable**.
- **Cache invalidation window during Valkey outage:** If Valkey is unreachable when a link is disabled, updated, or deleted, the invalidation failure is logged and a previously cached entry can remain served for up to `CACHE_TTL_SECONDS` (default `300` seconds) if Valkey recovers before TTL expiry.
- **Best-effort background click tracking:** Click persistence runs in `BackgroundTasks` after the `302` response is prepared; in-flight clicks can be lost if the server process crashes (`SIGKILL`) before DB commit or if PostgreSQL rejects the background write. When Valkey is down, click deduplication is skipped.
- **Daily-salted unique visitor metric:** `ip_hash` rotates daily in UTC using `HMAC-SHA256(IP_HASH_SECRET, "YYYY-MM-DD:ip")`. Multi-day unique counts represent `sum_of_daily_unique_visitors` rather than cross-day deduplicated visitors.
- **Reverse proxy headers:** `TRUST_PROXY_HEADERS` is `false` by default so clients cannot spoof `X-Forwarded-For`. When deploying behind Docker/Nginx in Step 3, enable `TRUST_PROXY_HEADERS=true` so users do not all appear as one proxy IP.

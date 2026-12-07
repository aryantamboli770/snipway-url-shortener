# Snipway — URL Shortener & Analytics Engine

Snipway is a full-stack URL shortener and privacy-preserving click analytics engine built with FastAPI, PostgreSQL 16, Valkey 8, React, TypeScript, Tailwind CSS, and Nginx.

---

## Features

- **Authentication & Authorization:** Argon2id password hashing (`pwdlib`), pinned HS256 JWTs (`PyJWT`), constant-time generic login errors (`401`), and admin CLI tooling (`create-admin`, `promote-admin`).
- **Link Management:** Cryptographic 7-character Base62 codes (`secrets`), case-sensitive custom aliases (`3–32` chars) with live availability checks, UTC expiries, enable/disable toggles, soft delete (preventing deleted code hijacking), and owner-only access (`404` for other users' links).
- **High-Speed Redirects & Caching:** HTTP `302 Found` redirects cached in Valkey (`BSD-3-Clause`) with TTL capped at `expires_at`, post-commit invalidation, Lua version checks to prevent stale cache race conditions, and automatic PostgreSQL fallback if Valkey is down.
- **Privacy-Preserving Analytics:** Non-blocking background click tracking storing UTC timestamp, referrer hostname only, device category, bot flag, and keyed daily `HMAC-SHA256` IP hash (raw IPs are never stored). Includes Valkey click deduplication and owner-only UTC date-range analytics.
- **Abuse Protection:** Strict URL validation (scheme, length, embedded credentials, control chars, private/reserved IPv4 & IPv6 including decimal/hex/octal/shorthand forms, redirect-loop checks against `SHORT_DOMAIN` & `PUBLIC_BASE_URL`, domain blocklist), per-user link quotas, admin disable endpoint, and atomic Valkey rate limiting (`429` + `Retry-After`).
- **Snipway Frontend:** Apple-inspired minimal UI in React + Vite + Tailwind CSS with Light/Dark themes, WCAG AA accessible blue accent, landing URL handoff across sign-in, dashboard CRUD, UTC analytics charts, and friendly 404/410 handling through Nginx.

---

## Known Limitations

- **No destination URL fetching:** The backend never fetches destination URLs. Rejecting private/reserved IP literals prevents client-side open redirects to local networks rather than server-side SSRF today. Public domains resolving to private IPs via DNS are not detected.
- **Fail-open rate limiting during Valkey outage:** If Valkey is unreachable, requests continue to be served (availability over strict throttling), which temporarily disables login brute-force and endpoint rate limiting while Valkey is down.
- **Cache invalidation window during Valkey outage:** If Valkey is down when a link is disabled, updated, or deleted, invalidation logs an error and a previously cached redirect may remain served for up to `CACHE_TTL_SECONDS` (`300s`) after Valkey recovers.
- **Best-effort background click tracking:** Clicks are persisted via FastAPI `BackgroundTasks` after preparing the `302` response; in-flight events can be lost on worker `SIGKILL` or background DB errors, and deduplication is skipped while Valkey is down.
- **Daily-salted unique visitor metric:** `ip_hash` rotates daily at `00:00 UTC`, so multi-day unique counts represent `sum_of_daily_unique_visitors` rather than cross-day deduplicated visitors.
- **Docker Desktop for Mac shared gateway IP:** On Docker Desktop for Mac, all clients hitting published ports arrive at Nginx from one Compose bridge gateway IP (for example, `172.28.20.1`), so they share IP-based rate limits and unique-visitor counts.
- **Frontend JWT in `localStorage`:** Keeps the backend stateless and avoids CSRF, but any XSS vulnerability can read `localStorage`. Production deployments handling higher-risk sessions should migrate to `HttpOnly; Secure; SameSite=Lax` cookies.

---

## Tech Stack & Why

| Layer | Technology | Why |
|-------|------------|-----|
| Backend API | FastAPI + Uvicorn (Python 3.12) | Async I/O, automatic OpenAPI docs, Pydantic v2 validation |
| Database | PostgreSQL 16 + SQLAlchemy 2.x + Alembic + `psycopg` 3 | ACID uniqueness for aliases, composite indexes, async driver, schema migrations |
| Cache & Rate Limit | Valkey 8 (`BSD-3-Clause`) + `redis-py` | Open-source BSD drop-in Redis-compatible store; atomic Lua scripts |
| Security | `pwdlib[argon2]` + `PyJWT` (`HS256`) | Modern Argon2id hashing and actively maintained JWT verification |
| Frontend | React 19 + TypeScript + Vite + Tailwind CSS v4 + `lucide-react` | Strict typing, fast production builds, minimal utility styling |
| Edge Proxy | Nginx `1.27-alpine` | Clean SPA vs. `/{code}` routing, unspoofable proxy IP headers, friendly 404/410 pages |

---

## Architecture Diagram

```mermaid
flowchart LR
    Client["Browser / API Client"] -->|":8080"| Nginx["Nginx Edge Proxy"]
    Nginx -->|"GET /, /login, /register, /dashboard, /links/*, /assets/*"| SPA["React SPA (dist/)"]
    Nginx -->|"GET /api/*, /docs, /redoc, /openapi.json"| API["FastAPI Backend :8000 (internal)"]
    Nginx -->|"GET /{code} (302 pass; 404/410 -> HTML)"| API
    API -->|"Versioned Cache + Rate Limit + Dedupe"| Valkey["Valkey 8 :6379"]
    API -->|"Users, Links, Background Clicks"| PG["PostgreSQL 16 :5432"]
```

---

## Database Schema

* **`users`**: `id` (`UUID` PK), `email` (`VARCHAR(255)` UNIQUE), `password_hash` (`VARCHAR(255)`), `is_admin` (`BOOLEAN`, default `false`), `created_at` (`TIMESTAMPTZ`).
* **`links`**: `id` (`UUID` PK), `user_id` (`UUID` FK → `users.id` ON DELETE CASCADE), `code` (`VARCHAR(32)` UNIQUE), `destination_url` (`TEXT`), `is_custom` (`BOOLEAN`), `is_active` (`BOOLEAN`), `expires_at` (`TIMESTAMPTZ` nullable), `deleted_at` (`TIMESTAMPTZ` nullable), `created_at` (`TIMESTAMPTZ`), `updated_at` (`TIMESTAMPTZ`). Index: `ix_links_user_created (user_id, created_at DESC)`.
* **`clicks`**: `id` (`UUID` PK), `link_id` (`UUID` FK → `links.id` ON DELETE CASCADE), `clicked_at` (`TIMESTAMPTZ`), `referrer_domain` (`VARCHAR(255)` nullable), `device_category` (`VARCHAR(20)`), `ip_hash` (`VARCHAR(64)`), `is_bot` (`BOOLEAN`). Index: `ix_clicks_link_clicked_at (link_id, clicked_at)`.

---

## API & Nginx Routing Reference

### Backend Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/health` | No | DB (`503` if down) and Valkey (`connected`/`disconnected`) status |
| `GET` | `/api/config` | No | Public runtime config (`app_name`, `public_base_url`) |
| `POST` | `/api/auth/register` | No | Register user (`201`, rate-limited) |
| `POST` | `/api/auth/login` | No | Authenticate and return HS256 JWT (`200`, rate-limited) |
| `GET` | `/api/auth/me` | Bearer | Current user profile |
| `POST` | `/api/links` | Bearer | Create short link (`201`, quota + URL validation + rate-limited) |
| `GET` | `/api/links` | Bearer | Paginated list of own non-deleted links |
| `GET` | `/api/links/{id}` | Bearer | Get single owned link (`404` if owned by another user) |
| `PATCH` | `/api/links/{id}` | Bearer | Update `is_active` / `expires_at`; invalidates Valkey after commit |
| `DELETE` | `/api/links/{id}` | Bearer | Soft delete (`204`); invalidates Valkey after commit |
| `GET` | `/api/links/{id}/analytics` | Bearer | Owner-only UTC click analytics (`start_date`, inclusive `end_date`) |
| `GET` | `/api/aliases/{alias}/available` | Bearer | Check custom alias format, reservations, and availability |
| `POST` | `/api/admin/links/{id}/disable` | Admin | Disable any non-deleted link and invalidate cache |
| `GET` | `/{code}` | No | Public redirect (`302`, `404`, `410`, `429`) + async click tracking |

All API errors follow one JSON shape: `{"error": {"code": "...", "message": "..."}}`.

### Nginx Edge Routing (`frontend/nginx.conf`)

| Path Pattern | Target | Error Handling |
|--------------|--------|----------------|
| `= /`, `^/(login\|register\|dashboard\|links\|analytics)(/\|$)` | SPA `index.html` | Serves React app (all top-level names reserved in backend) |
| `/assets/*` | Static Vite bundle | `404` if asset missing |
| `^/(api\|docs\|redoc)(/\|$)`, `= /openapi.json` | Backend `:8000` | `proxy_intercept_errors off` (returns FastAPI JSON/OpenAPI directly) |
| `^/[A-Za-z0-9_-]{3,32}$` | Backend `:8000` | `302`/`429` passed through; `404` → `/404.html` (HTTP 404); `410` → `/410.html` (HTTP 410) |
| Everything else (`/`) | Static file or SPA 404 | `error_page 404 /index.html` (HTTP 404 + React 404 view) |

---

## Environment Variables

* **Root Docker stack:** copy [.env.example](file:///Users/aryantamboli/Downloads/Project%20of%20Aruu/Url_shortener/.env.example) to `.env` in the repository root.
* **Local backend dev:** copy [backend/.env.example](file:///Users/aryantamboli/Downloads/Project%20of%20Aruu/Url_shortener/backend/.env.example) to `backend/.env`.

Generate two distinct ≥32-character secrets before starting:

```bash
python3 -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(32)); print('IP_HASH_SECRET=' + secrets.token_urlsafe(32))"
```

Key variables:
- `JWT_SECRET_KEY`, `IP_HASH_SECRET` (required, ≥32 chars each)
- `PUBLIC_BASE_URL`, `SHORT_DOMAIN` (`http://localhost:8080` in Docker; `http://localhost:8000` in local backend dev)
- `TRUST_PROXY_HEADERS` (`false` in local dev; `true` in Docker Compose), `TRUSTED_PROXY_CIDRS` (`127.0.0.1/32` locally; `${COMPOSE_SUBNET:-172.28.10.0/28}` in Docker Compose)
- `POSTGRES_PORT` (`5432`), `VALKEY_PORT` (`6379`), `FRONTEND_PORT` (`8080`), `COMPOSE_SUBNET` (`172.28.10.0/28`)
- `CACHE_TTL_SECONDS` (`300`), `CLICK_DEDUPE_SECONDS` (`60`), `USER_LINK_QUOTA` (`100`), `BLOCKED_DOMAINS`, `RATE_LIMIT_*_PER_MINUTE`

---

## Option A: Run Full Stack with Docker Compose (Recommended)

Run from the repository root:

```bash
# 1. Create root .env and set strong JWT_SECRET_KEY & IP_HASH_SECRET
cp .env.example .env

# 2. Build and start PostgreSQL, Valkey, FastAPI (runs Alembic automatically), and Nginx+React
docker compose up --build -d

# 3. Check container health
docker compose ps
```

Open **`http://localhost:8080`** in your browser.

To create an admin user inside the running Compose stack:

```bash
docker compose exec backend python -m app.cli create-admin --email admin@example.com
```

---

## Option B: Local Development Run (Without Containerized App)

1. Start PostgreSQL and Valkey (run in repo root):
   ```bash
   docker compose up -d postgres valkey
   ```
2. Setup and migrate backend (run in `backend/`):
   ```bash
   python3.12 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env
   # Edit .env and replace JWT_SECRET_KEY and IP_HASH_SECRET with >=32 char random strings
   alembic upgrade head
   uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```
3. Setup and run frontend (run in `frontend/`):
   ```bash
   npm ci
   npm run dev
   ```
   Open `http://127.0.0.1:5173`. Vite proxies `/api/*` to `http://127.0.0.1:8000`, and `/api/config` supplies `PUBLIC_BASE_URL` (`http://localhost:8000`) so copied links resolve directly to the backend redirect server.

---

## Testing & Security Audits

**Backend tests** (separate PostgreSQL test DB `url_shortener_test` + Valkey DB `/1`):
```bash
# One-time test DB creation (repo root)
docker compose exec postgres psql -U postgres -c "CREATE DATABASE url_shortener_test;"

# Run pytest (in backend/)
.venv/bin/pytest
```

**Frontend tests & build** (in `frontend/`):
```bash
npm test
npm run build
```

**Vulnerability audits:**
```bash
# Python (repo root)
backend/.venv/bin/pip-audit -r backend/requirements.txt

# Node (in frontend/)
npm audit
```

---

## Deployment & Proxy Notes

- Always terminate TLS (HTTPS) in front of Nginx and set `PUBLIC_BASE_URL`, `SHORT_DOMAIN`, and `CORS_ORIGINS` to your production HTTPS origin.
- Keep `backend` unexposed publicly (reachable only on the internal Docker bridge network) and keep `TRUSTED_PROXY_CIDRS` narrowed to your proxy's subnet so clients cannot spoof `X-Real-IP` / `X-Forwarded-For`.
- **Docker Desktop on Mac behavior:** When hitting a published Compose port from macOS (`127.0.0.1:8080`), Docker Desktop's VM NAT delivers traffic to Nginx with `$remote_addr` equal to the Compose bridge gateway IP (for example, `172.28.20.1` on a `172.28.20.0/28` subnet, observed directly in Nginx logs and Valkey `ratelimit:*` keys), while Nginx proxies to `backend` from its container IP inside `COMPOSE_SUBNET` (which FastAPI trusts via `TRUSTED_PROXY_CIDRS`). On a native Linux host, `$remote_addr` reflects the real client IP unless another upstream proxy sits in front.

---

## Troubleshooting

- **Backend refuses to start (`ValidationError` on `JWT_SECRET_KEY` / `IP_HASH_SECRET`):** Ensure `.env` exists in `backend/` (local run) or repo root (Docker Compose) with both secrets ≥ 32 characters.
- **`MissingGreenlet` or connection refused on `5432`:** Ensure PostgreSQL is running and `DATABASE_URL` uses `postgresql+psycopg://...`.
- **Rate limits not triggering or `cache: disconnected` in `/api/health`:** Valkey is unreachable; the app falls back to PostgreSQL and fails open on rate limits until Valkey is healthy.
- **Port conflict (`5432`, `6379`, or `8080` already in use):** Override `POSTGRES_PORT`, `VALKEY_PORT`, `FRONTEND_PORT`, and `COMPOSE_SUBNET` in `.env`.

---

## Interview Q&A (12 Questions)

1. **Why HTTP `302` instead of `301` for redirects?**
   Browsers cache `301` aggressively without hitting the server again. `302` forces revalidation so disabling, expiring, and click tracking continue working.
2. **How do you prevent stale redirects from entering the cache during a concurrent disable?**
   Cache invalidation runs *only after* `db.commit()` succeeds, atomically deleting `redirect:link:{code}` and incrementing `redirect:ver:{code}` in Valkey. Concurrent cache writes run a Lua script that aborts the `SET` if `redirect:ver:{code}` changed since the DB read began.
3. **What happens when Valkey goes down?**
   Redirects fall back directly to PostgreSQL (bounded by a 0.5s socket timeout). Rate limiting fails open so legitimate traffic isn't blocked, with the trade-off that brute-force protection is paused while Valkey is down.
4. **Why soft delete links instead of hard deleting?**
   Hard-deleting frees up the short code; another user could claim that alias and hijack old links shared across the web. Keeping `deleted_at` permanently reserves the code.
5. **Why `VARCHAR(32)` on `links.code` and no extra explicit index?**
   Generated codes are 7-char Base62, while custom aliases are 3–32 chars. A single `VARCHAR(32) UNIQUE` column handles both, and PostgreSQL automatically creates a unique B-tree index for `UNIQUE` constraints.
6. **Why return `404` instead of `403` when user B requests user A's link?**
   Returning `403` leaks that a resource with that UUID exists. `404` prevents ID enumeration.
7. **Is blocking private IPs in `url_service.py` SSRF protection?**
   Not today, because the backend never fetches destination URLs. It prevents client-side open redirects to visitors' local services (`localhost`, `127.0.0.1`, `169.254.169.254`, hex/octal/decimal forms) and adds defense-in-depth if link previewing is added later.
8. **Why does `ip_hash` rotate daily, and what does `sum_of_daily_unique_visitors` mean?**
   Hashing `YYYY-MM-DD:ip` with a secret key (`HMAC-SHA256`) prevents storing raw IPs or tracking users indefinitely across days. Over multi-day ranges, summing daily `COUNT(DISTINCT ip_hash)` yields the sum of daily uniques rather than cross-day unique users.
9. **How do you prevent concurrent requests from claiming the same custom alias?**
   Rely on PostgreSQL's `UNIQUE` index on `links.code` rather than check-then-act in Python, catching `IntegrityError` to return `409 Conflict` to losers while one wins `201`.
10. **How do you stop clients from spoofing `X-Forwarded-For` to bypass rate limits?**
    Backend is unexposed externally; Nginx overwrites `X-Real-IP` and `X-Forwarded-For` with `$remote_addr`; and FastAPI only trusts those headers if `TRUST_PROXY_HEADERS=true` and the TCP peer IP is inside the narrow `TRUSTED_PROXY_CIDRS` Compose subnet.
11. **How do you prevent SPA routes like `/dashboard` from colliding with `/{code}`?**
    All top-level SPA route segments (`login`, `register`, `dashboard`, `links`, `analytics`) are added to `RESERVED_ALIASES` on the backend, and Nginx explicitly routes them to `index.html` while routing `^/[A-Za-z0-9_-]{3,32}$` to FastAPI.
12. **What are the trade-offs of storing the JWT in `localStorage`?**
    It simplifies stateless API auth and avoids CSRF tokens, but any XSS vulnerability can exfiltrate the token. An `HttpOnly; Secure; SameSite=Lax` cookie protects against XSS token theft at the cost of needing CSRF protection.

---

## 3 Learner Challenges

1. **HttpOnly Cookie Auth Upgrade:** Replace `localStorage` bearer tokens with `HttpOnly; Secure; SameSite=Lax` cookies and double-submit or `Origin`-checked CSRF protection.
2. **Async Click Batching via Valkey Streams:** Instead of writing one DB row per `BackgroundTasks` execution, `XADD` clicks to a Valkey Stream on redirect and flush batches into PostgreSQL via a background worker.
3. **CSV Analytics Export & Custom QR Codes:** Add an owner-only `/api/links/{id}/analytics/export` streaming CSV endpoint and render crisp client-side SVG QR codes on the Dashboard.

---

## Dependency Licenses

- **Backend:** FastAPI (MIT), Uvicorn (BSD-3-Clause), Pydantic & pydantic-settings (MIT), SQLAlchemy (MIT), Alembic (MIT), PyJWT (MIT), pwdlib[argon2] (MIT), redis-py (MIT), email-validator (MIT), pytest (MIT), pytest-asyncio (Apache-2.0), httpx (BSD-3-Clause), **`psycopg[binary]` (`LGPL-3.0-or-later`)**.
- **Infrastructure:** PostgreSQL 16 (PostgreSQL License), Valkey 8 (`BSD-3-Clause`), Nginx (`BSD-2-Clause`).
- **Frontend:** React & React DOM (MIT), React Router (MIT), Vite (MIT), Tailwind CSS (MIT), `lucide-react` (ISC), Vitest & Testing Library (MIT).
- **Project License:** *Pending maintainer confirmation (`LICENSE` file intentionally omitted until confirmed).*

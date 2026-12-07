# Architectural Decision Records (ADR)

## ADR 1: Base62 Short Codes and `VARCHAR(32)` Code Column
- **Context**: Need short, web-safe, non-sequential generated codes as well as user-chosen custom aliases (3 to 32 characters).
- **Decision**: Use 7-character Base62 (`A-Z`, `a-z`, `0-9`) strings generated with Python's `secrets.choice`, stored in `links.code` as `VARCHAR(32)`.
- **Why**: 62⁷ ≈ 3.52 × 10¹² possible combinations with `secrets` prevents prediction attacks, and retrying up to 5 times on unique constraint violation handles collisions cleanly. Using `VARCHAR(32)` allows a single `code` column to store both 7-char generated codes and 3–32 char custom aliases, keeping lookup and uniqueness simple.

## ADR 2: HTTP 302 Found Redirects
- **Context**: Need to decide between 301 Permanent and 302 Found redirects.
- **Decision**: Use HTTP 302 Found for public short link redirection.
- **Why**: HTTP 301 responses are permanently cached by browsers and intermediate proxies without revalidation. If a link is subsequently disabled, updated, or expired, users with cached 301 responses would bypass our server entirely. HTTP 302 ensures every click hits our backend, enabling link status validation and click tracking.

## ADR 3: Soft Delete Pattern for Links
- **Context**: Handling link deletion without exposing deleted codes to hijacking.
- **Decision**: Store `deleted_at` timestamp rather than hard-deleting rows, and retain the code in the database.
- **Why**: If a short link code were hard-deleted, another user could claim the exact same custom alias or receive the same code later. Previous shared links would then redirect visitors to a new, unexpected destination (code hijacking). Soft delete keeps the code reserved indefinitely.

## ADR 4: Equal-Time Generic Authentication Error Responses
- **Context**: Login failures due to non-existent email vs. wrong password.
- **Decision**: Return the exact same HTTP 401 response (`INVALID_CREDENTIALS`: `"Invalid credentials"`) for both unknown emails and incorrect passwords, and run a valid Argon2 verification on a dummy hash when the user is not found.
- **Why**: Returning distinct errors like "User not found" vs. "Wrong password" enables email enumeration. Running a real Argon2 verification on unknown emails keeps response timing consistent so timing side-channels cannot distinguish registered vs. unregistered emails.

## ADR 5: Return 404 Not Found for Unauthorized Link Access
- **Context**: User attempting to read, modify, or delete a link belonging to another user.
- **Decision**: Return HTTP 404 Not Found instead of HTTP 403 Forbidden.
- **Why**: Returning 403 confirms to an unauthorized user that a link exists with that UUID. Returning 404 masks existence and prevents resource ID enumeration.

## ADR 6: URL Validation Without Fetching Destination URLs
- **Context**: User-provided destination URLs must be validated before storage, and we explicitly do not fetch destination URLs from the backend.
- **Decision**: Centralize validation in `app/services/url_service.py`: require `http`/`https`, max length 2048, reject control characters, embedded credentials (`user:pass@host`), whitespace in host, `localhost`/`.local` hostnames, configured blocklisted domains (`BLOCKED_DOMAINS`), private/loopback/link-local/reserved IPv4 & IPv6 literals (including decimal, hex, octal, and shorthand IPv4 forms), and redirect loops against both `SHORT_DOMAIN` and `PUBLIC_BASE_URL`.
- **Why**:
  - **Not SSRF protection today**: Because the backend never sends HTTP requests to destination URLs, rejecting private IPs does **not** protect against server-side SSRF today. Instead, it prevents creating shortened links that bounce visitors' browsers into their own `localhost` or private LAN services (client-side abuse / link hygiene) and provides defense-in-depth if a link previewer/checker is ever added later.
  - **Why not fetch URLs?** Fetching user-supplied URLs would introduce real SSRF risk, outbound latency, bandwidth cost, and reliability failures if a target site is temporarily down.
- **Known Limitation**: Public domain names whose DNS records resolve to private IP addresses are not detected because no live DNS lookups are performed.

## ADR 7: PyJWT with HS256 Pinned and Minimum 32-Character Secret
- **Context**: Signing and verifying access tokens safely with an actively maintained library.
- **Decision**: Use `PyJWT` (not `python-jose`), pin `algorithms=["HS256"]` during decoding, and abort application startup if `JWT_SECRET_KEY` is missing or shorter than 32 characters.
- **Why**: `python-jose` is effectively unmaintained and relies on older crypto wrappers, whereas `PyJWT` is actively maintained and MIT-licensed. Pinning `HS256` on decode prevents algorithm confusion attacks (`alg: none`), and a 32-character minimum secret resists offline HMAC brute-force attacks.

## ADR 8: Source of Truth for Custom Alias Availability
- **Context**: Concurrent requests attempting to claim the same custom alias.
- **Decision**: Rely on the PostgreSQL `UNIQUE` constraint on `links.code` as the single source of truth, catching `IntegrityError` to return HTTP 409 Conflict.
- **Why**: Pre-checking alias existence in application code creates a check-then-act race condition (TOCTOU). PostgreSQL guarantees exactly one concurrent insert succeeds (HTTP 201) while all conflicting inserts receive HTTP 409.

## ADR 9: Minimal Indexing & Dependency Licensing (`psycopg` LGPL)
- **Context**: Avoiding redundant database indexes and ensuring license compliance for a commercial/paid student pack.
- **Decision**:
  - Rely on the implicit unique B-tree indexes created by PostgreSQL `UNIQUE` constraints on `users.email` and `links.code` instead of creating duplicate explicit indexes; keep `(user_id, created_at DESC)` for link listings and `(link_id, clicked_at)` for click analytics.
  - Use `psycopg[binary]` (`psycopg` 3), which is licensed under **`LGPL-3.0-or-later`**, while all other dependencies use permissive licenses (MIT, BSD, Apache-2.0, ISC). No GPL or AGPL packages are used.
- **Why**: Redundant indexes waste disk space and slow down writes without improving reads. `psycopg` 3 is the standard maintained PostgreSQL driver for SQLAlchemy 2.x, and LGPL-3.0-or-later is compatible with our codebase when used as a library dependency.

## ADR 10: Valkey (BSD-3-Clause) + `redis-py` (MIT) with Versioned Cache Invalidation
- **Context**: Caching hot redirects without serving stale disabled/deleted links or breaking redirects during a cache outage.
- **Decision**:
  - Use **Valkey** (`valkey/valkey:8-alpine`, BSD-3-Clause) with `redis-py` (MIT), short socket timeouts (`VALKEY_TIMEOUT_SECONDS=0.5`), and a short default `CACHE_TTL_SECONDS=300`.
  - Cap cache TTL to `min(CACHE_TTL_SECONDS, seconds_until_expires_at)` so expired links are never served from cache.
  - Invalidate cache **only after `db.commit()` succeeds** via an atomic Lua script that deletes `redirect:link:{code}` and increments `redirect:ver:{code}`. Cache writes check that `redirect:ver:{code}` has not changed since the DB read began.
  - Fall back directly to PostgreSQL if Valkey is unreachable.
- **Why**: Valkey preserves a permissive BSD license. Version checking in Lua prevents a concurrent redirect that read an active row *before* a disable/delete commit from writing stale data into Valkey *after* invalidation. Keeping `CACHE_TTL_SECONDS=300` bounds any worst-case stale window if Valkey was unreachable during invalidation.

## ADR 11: Non-Blocking Click Tracking & Privacy-Preserving Analytics
- **Context**: Recording redirect analytics without delaying `302` responses or storing PII.
- **Decision**:
  - Dispatch click persistence via FastAPI `BackgroundTasks` after preparing the `302` response.
  - Store `clicked_at` (UTC), `referrer_domain` (hostname only), `device_category`, `is_bot`, and `ip_hash = HMAC-SHA256(IP_HASH_SECRET, f"{UTC_YYYY-MM-DD}:{client_ip}")`.
  - Deduplicate rapid repeat clicks per `(link_id, ip_hash)` in Valkey (`SET NX EX` for `CLICK_DEDUPE_SECONDS=60`).
  - Scope analytics queries in UTC with inclusive `start_date` and `end_date`, reporting multi-day unique counts as `sum_of_daily_unique_visitors`.
- **What Can Be Lost**: In-flight clicks can be lost on process `SIGKILL` after `302` is sent or on background DB write errors; deduplication is skipped while Valkey is down.

## ADR 12: Unspoofable Trusted Proxy Handling & Fail-Open Rate Limiting
- **Context**: Running FastAPI behind Nginx in Docker without allowing clients to spoof `X-Forwarded-For` / `X-Real-IP`.
- **Decision**:
  - Keep `backend` internal to the Docker Compose network (no host port published in full-stack Compose).
  - Have Nginx overwrite `X-Real-IP $remote_addr` and `X-Forwarded-For $remote_addr` (ignoring client-supplied forwarding headers).
  - In FastAPI (`rate_limit_service.py`), keep `TRUST_PROXY_HEADERS=false` by default in local dev, and when `true` in Compose, accept proxy headers **only** when the immediate TCP peer IP falls inside the narrow fixed `TRUSTED_PROXY_CIDRS` Compose subnet (`172.28.10.0/28` by default, configurable via `COMPOSE_SUBNET`). Note: on Docker Desktop for Mac, traffic from macOS into a published port arrives at Nginx with `$remote_addr` equal to the Compose bridge gateway IP (observed as `172.28.20.1` on `172.28.20.0/28`).
  - Fail open (allow traffic and log a warning) if Valkey is unreachable.
- **Why**: Prevents clients from forging headers to bypass rate limits or poison analytics hashes while handling reverse-proxy deployments cleanly. Failing open preserves redirect availability at the documented cost of temporarily disabling brute-force rate limits while Valkey is down.

## ADR 13: Snipway Frontend Auth Token Storage & WCAG AA Contrast
- **Context**: Choosing browser JWT storage and accessible light/dark accent colors.
- **Decision**:
  - Store the Bearer JWT in `localStorage` (`snipway_access_token`) with a single centralized API client (`frontend/src/lib/api.ts`) handling `401` auto-logout and `429 Retry-After`.
  - **XSS Trade-off**: Keeping the JWT in `localStorage` avoids CSRF and keeps the backend stateless for a student project, **but any XSS vulnerability can read `localStorage`**. In production, switching to `HttpOnly; Secure; SameSite=Lax` cookies mitigates token theft via XSS. React's automatic escaping and avoiding `dangerouslySetInnerHTML` reduce XSS surface in this app.
  - **WCAG AA Accent Contrast**:
    - Light mode (`#F5F5F7` bg, `#FFFFFF` card): `#0066CC` achieves **5.57:1** on `#FFFFFF` and **5.11:1** on `#F5F5F7` (both as text and as button background with `#FFFFFF` text).
    - Dark mode (`#000000` bg, `#1C1C1E` card): `#3B9EFF` achieves **6.09:1** on `#1C1C1E` and **7.52:1** on `#000000` for accent text, while `#0066CC` achieves **5.57:1** for buttons with `#FFFFFF` text (and `3.06:1`/`3.77:1` UI component contrast against dark surfaces).

## ADR 14: Nginx Routing Split & Reserved Frontend Routes
- **Context**: Avoiding collisions between SPA browser routes (`/login`, `/dashboard`, `/links/...`) and short-code redirects (`/{code}`), while serving friendly HTML 404/410 pages for unknown or disabled short links.
- **Decision**:
  - Reserve every top-level SPA route segment (`login`, `register`, `dashboard`, `links`, `analytics`) in `backend/app/services/link_service.py`'s `RESERVED_ALIASES`.
  - Route `/`, `/login`, `/register`, `/dashboard`, `/links/*`, `/analytics/*`, and `/assets/*` directly to static SPA files in Nginx.
  - Proxy `/api/*`, `/docs`, `/redoc`, `/openapi.json` to FastAPI with `proxy_intercept_errors off` (preserving JSON errors).
  - Proxy `^/[A-Za-z0-9_-]{3,32}$` to FastAPI with `proxy_intercept_errors on` and `error_page 404 /404.html; error_page 410 /410.html;` so browsers see friendly Snipway 404/410 pages while preserving HTTP `404` and `410` status codes.

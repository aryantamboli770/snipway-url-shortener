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
- **Decision**: Centralize validation in `app/services/url_service.py`: require `http`/`https`, max length 2048, reject control characters, embedded credentials (`user:pass@host`), whitespace in host, `localhost`/`.local` hostnames, configured blocklisted domains (`BLOCKED_DOMAINS`), private/loopback/link-local/reserved IPv4 & IPv6 literals (including decimal, hex, octal, and shorthand IPv4 forms), and the app's own `SHORT_DOMAIN` (redirect loops).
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
  - Use `psycopg[binary]` (`psycopg` 3), which is licensed under **`LGPL-3.0-or-later`**, while all other dependencies use permissive licenses (MIT, BSD, Apache-2.0, PSF/ISC). No GPL or AGPL packages are used.
- **Why**: Redundant indexes waste disk space and slow down writes without improving reads. `psycopg` 3 is the standard maintained PostgreSQL driver for SQLAlchemy 2.x, and LGPL-3.0-or-later is compatible with our codebase when used as a library dependency.

## ADR 10: Valkey (BSD-3-Clause) + `redis-py` (MIT) with Versioned Cache Invalidation
- **Context**: Caching hot redirects without serving stale disabled/deleted links or breaking redirects during a cache outage.
- **Decision**:
  - Use **Valkey** (`valkey/valkey:8-alpine`, BSD-3-Clause) with `redis-py` (MIT), short socket timeouts (`VALKEY_TIMEOUT_SECONDS=0.5`), and a short default `CACHE_TTL_SECONDS=300`.
  - Cap cache TTL to `min(CACHE_TTL_SECONDS, seconds_until_expires_at)` so expired links are never served from cache.
  - Invalidate cache **only after `db.commit()` succeeds** via an atomic Lua script that deletes `redirect:link:{code}` and increments `redirect:ver:{code}`. Cache writes check that `redirect:ver:{code}` has not changed since the DB read began.
  - Fall back directly to PostgreSQL if Valkey is unreachable.
- **Why**:
  - Valkey keeps an open-source BSD license (unlike Redis 7.4+ SSPL/RSALv2).
  - Without version checking, a concurrent redirect that read an active row *before* a disable/delete commit could write the stale row into Valkey *after* invalidation ran (cache race). Checking `redirect:ver:{code}` atomically in Lua prevents stale cache repopulation.
  - If Valkey is unreachable during invalidation, logging the failure and keeping `CACHE_TTL_SECONDS=300` bounds the worst-case stale window to 5 minutes after Valkey recovers.

## ADR 11: Non-Blocking Click Tracking & Privacy-Preserving Analytics
- **Context**: Recording redirect analytics without delaying `302` responses or storing PII (raw IPs / full referrer URLs).
- **Decision**:
  - Dispatch click persistence via FastAPI `BackgroundTasks` after preparing the `302` redirect response.
  - Store `clicked_at` (UTC), `referrer_domain` (hostname only), `device_category` (`mobile`, `tablet`, `desktop`, `bot`, `unknown`), `is_bot`, and `ip_hash = HMAC-SHA256(IP_HASH_SECRET, f"{UTC_YYYY-MM-DD}:{client_ip}")`.
  - Deduplicate rapid repeat clicks per `(link_id, ip_hash)` in Valkey (`SET NX EX` for `CLICK_DEDUPE_SECONDS=60`).
  - Scope analytics queries in UTC with inclusive `start_date` and `end_date`, and report multi-day unique counts explicitly as `sum_of_daily_unique_visitors`.
- **Why**:
  - Background writes keep redirect latency low and unaffected by analytics DB load.
  - Keyed daily HMAC hashes prevent reversing IPs and rotate every UTC day, meaning cross-day unique visitors cannot be linked; reporting `sum_of_daily_unique_visitors` accurately communicates what the metric measures.
- **What Can Be Lost**: In-flight clicks can be lost if the worker process crashes/`SIGKILL`s after sending the `302` response and before the background DB commit completes, or if PostgreSQL errors during the background write. If Valkey is down, click deduplication is skipped (clicks are still recorded).

## ADR 12: Fail-Open Rate Limiting & Untrusted Proxy Headers by Default
- **Context**: Protecting auth, link creation, and redirect endpoints from abuse without taking down the service if Valkey fails, while preventing IP-spoofing bypasses.
- **Decision**:
  - Enforce fixed-window counters in Valkey via an atomic Lua script (`429` with `Retry-After` header).
  - Fail open (allow traffic and log a warning) if Valkey is unreachable.
  - Keep `TRUST_PROXY_HEADERS=false` by default so `X-Forwarded-For` / `X-Real-IP` headers are ignored unless explicitly enabled behind a trusted reverse proxy in Docker/production.
- **Why**: A cache outage should not cause a full redirect/login outage; however, failing open removes login brute-force and rate-limit protection while Valkey is down (documented in `README.md`). Ignoring `X-Forwarded-For` by default prevents clients from spoofing random IPs to bypass rate limits or poison IP hashes, while the `TRUST_PROXY_HEADERS` toggle prepares Step 3 reverse-proxy deployments where all Docker traffic would otherwise share the proxy's IP.

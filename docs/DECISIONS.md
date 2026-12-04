# Architectural Decision Records (ADR)

## ADR 1: Base62 Short Codes and `VARCHAR(32)` Code Column
- **Context**: Need short, web-safe, non-sequential generated codes as well as user-chosen custom aliases (3 to 32 characters).
- **Decision**: Use 7-character Base62 (`A-Z`, `a-z`, `0-9`) strings generated with Python's `secrets.choice`, stored in `links.code` as `VARCHAR(32)`.
- **Why**: 62⁷ ≈ 3.52 × 10¹² possible combinations with `secrets` prevents prediction attacks, and retrying up to 5 times on unique constraint violation handles collisions cleanly. Using `VARCHAR(32)` allows a single `code` column to store both 7-char generated codes and 3–32 char custom aliases, keeping lookup and uniqueness simple.

## ADR 2: HTTP 302 Found Redirects
- **Context**: Need to decide between 301 Permanent and 302 Found redirects.
- **Decision**: Use HTTP 302 Found for public short link redirection.
- **Why**: HTTP 301 responses are permanently cached by browsers and intermediate proxies without revalidation. If a link is subsequently disabled, updated, or expired, users with cached 301 responses would bypass our server entirely. HTTP 302 ensures every click hits our backend, enabling link status validation (and analytics/click counting in Step 2).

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
- **Decision**: Centralize validation in `app/services/url_service.py`: require `http`/`https`, max length 2048, reject control characters, embedded credentials (`user:pass@host`), whitespace in host, `localhost`/`.local` hostnames, private/loopback/link-local/reserved IPv4 & IPv6 literals (including decimal, hex, octal, and shorthand IPv4 forms), and the app's own `SHORT_DOMAIN` (redirect loops).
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
  - Rely on the implicit unique B-tree indexes created by PostgreSQL `UNIQUE` constraints on `users.email` and `links.code` instead of creating duplicate explicit indexes; keep the composite index `(user_id, created_at DESC)` for paginated user link listings.
  - Use `psycopg[binary]` (`psycopg` 3), which is licensed under **`LGPL-3.0-or-later`**, while all other dependencies use permissive licenses (MIT, BSD, Apache-2.0, PSF/ISC). No GPL or AGPL packages are used.
- **Why**: Redundant indexes waste disk space and slow down writes without improving reads. `psycopg` 3 is the standard, maintained PostgreSQL driver for SQLAlchemy 2.x, and LGPL-3.0-or-later is compatible with our codebase when used as a library dependency (no GPL/AGPL contamination).

# PostgreSQL Connection Foundation

- Status: **Implemented infrastructure foundation; not wired into application startup or business routes**
- Date: 2026-12-10
- Branch: `feat/postgres-connection-foundation`
- Depends on: PR #7 verified identity foundation and PR #9 role authorization POC

## What this change adds

- Explicit `FINANCE_HELPER_DATABASE_URL` configuration; no generic `DATABASE_URL` fallback.
- PostgreSQL-only URL validation and fail-closed remote TLS requirement.
- Localhost connections are allowed only when `FINANCE_HELPER_ENV=development` is explicitly set.
- Bounded async connection-pool settings with conservative defaults and validated upper limits.
- Explicit pool open function; importing the app does not open a connection, create a database, or contact a provider.
- Transaction-local `app.current_user_id` and `app.current_organization_id` context using parameterized `set_config(..., true)` so the settings are scoped to the transaction and cleared at commit/rollback.
- UUID validation before acquiring a pooled connection.
- Unit tests for unsafe DSNs, missing configuration, pool bounds and transaction-local context setup.

## Critical trust boundary

`tenant_transaction` is a low-level primitive, not an authorization function. Its caller must already have:

1. Verified the access token cryptographically using the configured issuer/JWKS/audience.
2. Resolved the verified `(issuer, subject)` to an internal user ID through a protected server-side identity mapping.
3. Loaded the requested organization membership from the database and confirmed it is active.
4. Checked the role/permission for the requested operation.

Never pass user or organization IDs directly from browser input or unverified token claims. The current repository does not yet implement steps 2–4 in FastAPI, and the existing reconciliation preview routes remain stateless, development-only and synthetic-data-only. No business route is wired to this pool.

## Deliberate non-goals

- No provider selected or account created.
- No database, credentials, connection string, migration or production schema created.
- No application startup connection or database health dependency added.
- No auth provider, identity mapping query, membership repository, role guard, persistence, upload, export or background job integration.
- No production or taxpayer data accepted.

## Configuration contract

Set `FINANCE_HELPER_DATABASE_URL` only in an approved local development environment or secret manager; never commit it. Remote hosts must include `sslmode=require`, `verify-ca` or `verify-full`. Localhost is permitted only in explicit development mode. Optional pool variables:

- `FINANCE_HELPER_DB_POOL_MIN_SIZE` (default 1; maximum 10)
- `FINANCE_HELPER_DB_POOL_MAX_SIZE` (default 5; maximum 20)
- `FINANCE_HELPER_DB_POOL_TIMEOUT_SECONDS` (default 5; maximum 30)

The caller that opens the pool owns its lifecycle and must close it at shutdown. No app lifecycle hook is added in this change because no provider/DSN is approved.

## Validation boundary

The tests in `tests/test_postgres_connection.py` validate configuration and transaction-context behavior with fakes. They do not prove connectivity, RLS behavior through a real PostgreSQL pool, connection-pool reset under concurrency, or provider-specific authentication. Those remain integration gates before the connection layer can be used by any route.

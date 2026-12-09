# Application Database Pool Lifecycle

- Status: **optional pool lifecycle implemented and covered by tests; no provider or production database selected**
- Runtime data: synthetic tests only
- Depends on the explicit PostgreSQL settings and FastAPI authorization dependency foundations.

## Startup and shutdown contract

The FastAPI application owns the optional async PostgreSQL pool through its lifespan:

1. At startup, `app.state.postgres_pool` is initialized to `None`.
2. If `FINANCE_HELPER_DATABASE_URL` is absent or blank, no connection attempt occurs and the pool remains unavailable. Tenant-protected dependencies therefore fail closed with HTTP 503.
3. If an explicit DSN is present, the existing PostgreSQL settings validation and bounded pool opener run. Invalid configuration or connection failure aborts application startup; the error returned by the app does not include driver details or the DSN.
4. On shutdown, the pool is closed and the application state is reset to `None`, including when the application exits through an exception after startup.

Pool size and timeout remain governed by the bounded `FINANCE_HELPER_DB_POOL_*` settings. The pool opener does not create a database, run migrations, provision roles, or choose a provider.

## Browser request compatibility

The CORS allow-header list includes `X-Organization-ID`, which the future tenant dependency uses as a requested organization selector. It is not an authorization credential; verified identity, active membership and role permission are checked server-side inside the same database transaction.

## Tests

- Startup without a DSN does not call the pool opener.
- Explicit configuration opens the pool and application shutdown closes it exactly once.
- Pool initialization failure aborts startup without returning the underlying driver message or connection string.
- The existing tenant authorization dependency continues to return 503 while no pool is configured.

## Not production-ready

No provider has been selected, no production database has been provisioned, no production migration or least-privilege runtime principal exists, and no persistent business route is connected. The reconciliation preview routes remain stateless and development-only. Do not add real taxpayer/customer data or credentials at this stage.

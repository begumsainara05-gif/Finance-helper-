# Async PostgreSQL pool integration tests

- Status: **synthetic integration coverage**
- Runs against the disposable PostgreSQL 16 service in GitHub Actions.
- Uses only fixed fabricated organization, user, membership and client rows.
- Depends on the PostgreSQL POC schema, RLS policies, role policies and provider-identity migration being applied first.

## What is exercised

The tests call the actual `open_postgres_pool()` and `tenant_transaction()` helpers from `backend/app/db/postgres.py`, rather than a fake pool.

They verify:

1. A pooled connection sees only the tenant selected by the trusted test fixture.
2. A subsequent transaction reusing the pool without tenant context sees no tenant rows.
3. Two concurrent async tenant transactions remain isolated.
4. A transaction rollback after an exception does not leave actor or organization context for the next borrower.
5. The non-login `finance_helper_app` role is assumed locally inside each test transaction.

The integration fixture seeds users by UUID only because the issuer-scoped identity POC has replaced the earlier single-provider `identity_subject` column.

## Run locally

Use a disposable PostgreSQL database only. Apply the repository's POC SQL scripts in the same order as the `postgres-poc` CI job, then set both variables:

- `DATABASE_URL` for the test fixture's administrator-only setup connection.
- `FINANCE_HELPER_DATABASE_URL` for the async helper under test.
- `FINANCE_HELPER_ENV=development` to permit the local test database.

Then run:

    pytest -q tests/integration/test_async_postgres_connection.py

Never point these tests at production or a database containing customer or taxpayer data.

## Limitations

This proves transaction-context behavior for the async helper against the disposable POC schema. It does not implement or prove verified identity mapping in FastAPI, active membership lookup in application code, route authorization, production credentials, provider compatibility, backup recovery, or readiness to accept real taxpayer data. The test uses an administrator setup DSN and explicitly executes `SET LOCAL ROLE finance_helper_app` inside each transaction; production must use a separately provisioned least-privilege runtime connection role.

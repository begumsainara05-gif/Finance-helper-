# FastAPI-to-PostgreSQL security harness

- Status: **synthetic integration test only**
- No identity provider or production database is selected.
- The FastAPI preview remains stateless and development-only.

## What this milestone adds

The test suite uses a real disposable PostgreSQL 16 service and a small psycopg connection pool to exercise the RLS policies under pooled and concurrent access. It verifies:

1. The application role is NOLOGIN, NOSUPERUSER, NOINHERIT and NOBYPASSRLS.
2. A single physical connection reused across transactions does not retain transaction-local actor or organization settings.
3. Two concurrent tenant requests on separate pooled connections see only their own synthetic client rows.
4. A revoked membership is denied on the next request.
5. Cross-tenant inserts are rejected and updates to foreign rows affect zero rows.

The pool tests use transaction-local role and set_config operations only inside an explicit transaction. This is the database-context contract future FastAPI request dependencies must follow.

## CI and local execution

The dedicated PostgreSQL CI job applies the synthetic schema, constraints and RLS policies, then runs:

    pytest -q tests/integration/test_postgres_rls_pool.py

The tests require DATABASE_URL to point to a disposable PostgreSQL database where the POC scripts have already been applied. They seed only fabricated organization, user, membership and client rows.

## Security limitations

This does **not** implement or prove:

- JWT signature, issuer, audience, expiry or key-rotation verification.
- FastAPI authentication middleware or server-side membership authorization.
- Safe tenant selection from verified identity claims.
- Production pool configuration, pooler compatibility or failure recovery.
- Background-worker authorization, file/object-storage isolation, audit immutability, backup restoration or retention.
- Full application-level tenant isolation.

The test identities and tenant IDs are fixed synthetic fixtures. Do not accept browser-supplied actor IDs as trusted identity. The future request dependency must derive actor identity only from verified credentials, check active membership, begin a transaction, set transaction-local context, and execute protected queries on that same connection/transaction. A green test suite is not permission to accept real taxpayer data.

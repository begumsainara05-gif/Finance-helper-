# Tenant RLS experiment (synthetic data only)

**Status: experimental CI proof, not production security certification.**

## Run order
1. 001_tenant_schema.sql
2. 002_tenant_constraint_checks.sql
3. 003_tenant_rls_policies.sql
4. 004_tenant_rls_assertions.sql

Run as the disposable database administrator. The scripts create a finance_helper_app role with NOLOGIN, NOSUPERUSER and NOBYPASSRLS; CI uses SET ROLE to exercise its limited grants. Never reuse this role or schema in a real environment.

## Assertions
- An active member sees only their own organization and client rows.
- A known foreign ID cannot be used to read another organization's rows.
- RLS rejects a cross-organization insert.
- Transaction-local actor/organization settings do not leak into the next transaction on the same connection.
- A revoked membership no longer grants tenant visibility.

## Limitations
This validates PostgreSQL policy behavior for a narrow synthetic schema only. It does not validate JWT signature/issuer/audience/expiry verification, FastAPI middleware, actual connection-pool behavior under concurrent requests, authorization caching, worker/job authorization, storage permissions, audit immutability, backups, recovery, or retention.

The application must set tenant context only after server-side identity and membership verification, using transaction-local settings in the same transaction as protected queries. Never trust actor IDs or tenant context supplied by the browser. Every ordinary tenant request must use a non-owner, non-superuser, non-BYPASSRLS database role.

A green CI run is a narrow regression check—not proof that the product is production-ready or safe for real taxpayer data.

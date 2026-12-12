# Supabase Mumbai synthetic integration runbook

- Status: **development preparation only — no live database connection or schema deployment**
- Intended project region: Mumbai (`ap-south-1`)
- Data boundary: fabricated records only
- Related architecture: [ADR-001](17-auth-database-architecture-decision.md), [PostgreSQL schema plan](19-postgresql-schema-and-tenant-safety-plan.md), [provider POC](20-provider-evaluation-and-synthetic-poc.md)

## 1. Scope and non-goals

This runbook prepares the existing FastAPI/PostgreSQL infrastructure for a controlled Supabase proof-of-concept. It does not select Supabase for production, connect the application, create provider roles, run migrations, configure authentication, or authorize customer data.

The existing SQL under `database/poc/` is an experimental schema in the `finance_helper_poc` namespace. It is **not** a production migration set. Do not paste those scripts into the Supabase SQL editor or run them against the new project as a shortcut.

## 2. Connection mode

For the first remote proof-of-concept, prefer the Supabase **transaction-mode pooler** connection string when the deployment environment requires IPv4 compatibility or short-lived serverless connections. Use the project dashboard's Connect panel to obtain the current connection details; never copy credentials into GitHub, issue comments, chat, screenshots, or source files.

Required safeguards:

- Require TLS in the PostgreSQL DSN (`sslmode=require` or stricter).
- Keep the DSN only in the backend runtime's secret environment, under `FINANCE_HELPER_DATABASE_URL`.
- Never expose the DSN, database password, Supabase secret/service-role key, or any privileged credential to Vite/browser variables (for example, never use a `VITE_*` prefix).
- Do not use a Supabase secret/service-role key for ordinary tenant queries. The backend database role must be least-privilege and must not bypass RLS.
- Keep the pool bounded; current defaults are minimum 1, maximum 5, timeout 5 seconds. Re-measure and tune only against the actual plan and workload.
- Transaction-mode poolers do not preserve session state between transactions. Tenant context must remain transaction-local and every protected operation must use the same transaction as its authorization check.
- Psycopg automatic server-side prepared statements are disabled in the shared pool configuration (`prepare_threshold=None`) for transaction-pooler compatibility. Parameterized SQL remains in use.

Do not use session-mode assumptions, session-level `SET` state, temporary tables, or session advisory locks in application request paths.

## 3. Identity and tenant boundary

Supabase Auth is not yet configured as the app's identity provider. The existing OIDC verifier is provider-neutral and requires explicit JWKS URL, issuer and audience settings. Before wiring it to Supabase Auth, prove the exact access-token issuer, audience, JWKS discovery/rotation, expiry, revocation/logout behavior and stable subject semantics using synthetic accounts.

The required request sequence remains:

1. Verify the bearer token signature, issuer, audience and time claims in FastAPI.
2. Resolve the exact `(issuer, subject)` pair to an internal user using the restricted resolver role.
3. Check the requested organization's current active membership and permission.
4. Open one database transaction, set transaction-local identity/organization context, and perform the authorized operation in that same transaction.
5. Use explicit organization filters as well as RLS. Never trust a browser-supplied user ID, organization ID, role, or membership status.

No email-based automatic account linking. Do not infer an internal user from an email address.

## 4. Migration and role policy

Before any SQL is run against Supabase, prepare a separately reviewed, versioned migration set that is compatible with Supabase's managed Postgres role model. The existing POC scripts create and alter PostgreSQL roles and assume a disposable database administrator; that assumption must not be carried over without checking Supabase's current role privileges and project configuration.

The migration review must explicitly cover:

- Schema ownership and grants for every application, identity-resolver and worker role.
- RLS enabled and forced where supported on every tenant-owned table.
- No application login role with superuser or `BYPASSRLS` privileges.
- `SECURITY DEFINER` ownership, pinned `search_path`, narrow EXECUTE grants and no PUBLIC execution.
- Transaction-pooler compatibility for all request and worker operations.
- Migration forward/rollback behavior on a disposable project.
- Exact Supabase platform roles and default grants; do not assume a role name or privilege based on generic PostgreSQL examples.

Do not create roles, alter default privileges, enable extensions, or apply a migration in the live project until the SQL has passed isolated PostgreSQL CI and a provider-specific privilege review.

## 5. Synthetic acceptance gates

A Supabase POC is not accepted until all of these pass using the actual FastAPI connection path and the intended non-privileged role:

- Valid, expired, wrong-issuer, wrong-audience and forged token behavior.
- Membership revocation and role downgrade effective on the next request.
- Cross-tenant read, write, update, delete, search, count, sort, pagination and export denial.
- RLS enforcement under the real pooler mode, including concurrent requests from different tenants.
- Transaction-local context cleared on commit, rollback, exception and cancellation.
- Resolver role cannot read business tables or write identity mappings.
- App role cannot read global external-identity mappings or bypass RLS.
- Private Storage access, wrong-tenant access denial and short-lived signed URL expiry.
- Backup/restore into an isolated destination, retention/deletion evidence and cost/quota review.

All fixtures must be fabricated. Never upload real GST exports, customer names, GSTINs, invoices, bank data, credentials or other personal/business data.

## 6. Operator checklist before a connection is attempted

- [ ] Confirm the project overview shows Mumbai (`ap-south-1`).
- [ ] Confirm the plan and compute selection in billing; do not upgrade or add payment details as part of this POC.
- [ ] Obtain a backend-only connection string from the dashboard Connect panel.
- [ ] Store it in a private backend runtime secret store, not in GitHub or frontend configuration.
- [ ] Confirm the selected connection mode and pooler port from the dashboard; do not guess or hand-edit hostnames.
- [ ] Confirm TLS is required.
- [ ] Run the isolated PostgreSQL CI suite and provider-role review first.
- [ ] Use only the synthetic acceptance fixtures.
- [ ] Record measured latency, pool behavior, quotas and any provider-specific limitations.

The current repository intentionally does not contain the project reference, database password, API keys or connection string. Those values are environment-specific secrets and must remain outside source control.

## 7. Current decision

Supabase Mumbai is the **provisional development POC target**, not an approved production provider. No live connection, migration, Auth configuration, Storage bucket, or deployment has been performed by this change. Production remains **NO-GO** until the provider decision record in `docs/20-provider-evaluation-and-synthetic-poc.md` is complete and independently reviewed.

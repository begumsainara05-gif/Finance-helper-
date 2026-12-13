# Supabase Mumbai synthetic integration runbook

- Status: **Free-tier development POC target selected — no live database connection or schema deployment**
- Cost ceiling: **₹0 / US$0 per month**; no upgrades, add-ons, payment methods, or paid external services
- Intended project region: Mumbai (`ap-south-1`)
- Data boundary: fabricated records only
- Related architecture: [ADR-001](17-auth-database-architecture-decision.md), [PostgreSQL schema plan](19-postgresql-schema-and-tenant-safety-plan.md), [provider POC](20-provider-evaluation-and-synthetic-poc.md)

## 1. Scope and non-goals

This runbook prepares the existing FastAPI/PostgreSQL infrastructure for a controlled Supabase Free-tier development proof-of-concept. The selected development target is the existing Mumbai project (`ap-south-1`). This is not production provider approval. It does not connect the application, create provider roles, run migrations, configure authentication, or authorize customer data. Follow `docs/111-supabase-free-tier-zero-cost-guardrails.md`; stop rather than upgrade if a feature exceeds the free allowance.

The existing SQL under `database/poc/` is an experimental schema in the `finance_helper_poc` namespace. It is **not** a production migration set. Do not paste those scripts into the Supabase SQL editor or run them against the new project as a shortcut.

## 2. Connection mode

For this FastAPI service, choose the connection mode based on the actual hosting network and process model. Supabase recommends a **direct connection** for a persistent backend when the host supports IPv6. If the backend host is IPv4-only, use the **shared session-mode pooler**. Use the **transaction-mode pooler** only if the backend is short-lived/serverless or otherwise requires transaction pooling. The exact host, username and port must come from the project's Connect panel; never guess or hand-edit them. Supabase documents the custom-role shared-pooler username as `[ROLE].[PROJECT-REF]`.

Required safeguards:

- Require TLS in the PostgreSQL DSN (`sslmode=require` or stricter).
- Keep the DSN only in the backend runtime's secret environment, under `FINANCE_HELPER_DATABASE_URL`.
- Never expose the DSN, database password, Supabase secret/service-role key, or any privileged credential to Vite/browser variables (for example, never use a `VITE_*` prefix).
- Do not use a Supabase secret/service-role key for ordinary tenant queries. The backend database role must be least-privilege and must not bypass RLS.
- Keep the pool bounded; current defaults are minimum 1, maximum 5, timeout 5 seconds. Re-measure and tune only against the actual plan and workload.
- Transaction-mode poolers do not preserve session state between transactions. Tenant context must remain transaction-local and every protected operation must use the same transaction as its authorization check. The application already uses `SET LOCAL ROLE` and transaction-local settings; still verify them on the chosen actual connection mode.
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

Supabase supports custom PostgreSQL group roles and login roles. The POC now includes `database/poc/027_supabase_runtime_role.sql`: it creates a dedicated `finance_helper_api` login with `NOINHERIT`, no superuser/CREATEDB/CREATEROLE/REPLICATION/BYPASSRLS privileges, and membership only in the two existing constrained roles. It deliberately creates the login without a password; configure a strong password out-of-band only after review. The API login must use `SET LOCAL ROLE finance_helper_identity_resolver` for identity lookup and `SET LOCAL ROLE finance_helper_app` for tenant operations. The 027 assertion script checks the role attributes, membership options, and separation of table privileges. This remains a disposable POC role bootstrap, not a production schema migration.

The migration review must explicitly cover:

- Schema ownership and grants for every application, identity-resolver and worker role.
- RLS enabled and forced where supported on every tenant-owned table.
- No application login role with superuser or `BYPASSRLS` privileges.
- `SECURITY DEFINER` ownership, pinned `search_path`, narrow EXECUTE grants and no PUBLIC execution.
- Transaction-pooler compatibility for all request and worker operations.
- Migration forward/rollback behavior on a disposable project.
- Exact Supabase platform roles and default grants; do not assume a role name or privilege based on generic PostgreSQL examples.
- The custom login username format for the selected connection mode; for the shared pooler Supabase documents `[ROLE].[PROJECT-REF]`.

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
- [ ] Confirm the Mumbai project is on the Free plan; do not upgrade, add payment details, or select paid compute/add-ons.
- [ ] Keep the total project budget at ₹0 / US$0. If any screen requests payment or an upgrade, stop.
- [ ] Obtain a backend-only connection string from the dashboard Connect panel.
- [ ] Store it in a private backend runtime secret store, not in GitHub or frontend configuration.
- [ ] Confirm the backend host supports IPv6; choose direct connection if it does, shared session pooler if IPv4-only, and transaction pooler only for short-lived/serverless workloads.
- [ ] Confirm the selected connection mode and port from the dashboard; do not guess or hand-edit hostnames.
- [ ] Create the dedicated runtime login only after the role migration is reviewed; set its password out-of-band and never commit it.
- [ ] Confirm TLS is required.
- [ ] Run the isolated PostgreSQL CI suite and provider-role review first.
- [ ] Use only the synthetic acceptance fixtures.
- [ ] Record measured latency, pool behavior, quotas and any provider-specific limitations.

The current repository intentionally does not contain the project reference, database password, API keys or connection string. Those values are environment-specific secrets and must remain outside source control.

## 7. Current decision

Supabase Free Mumbai (`ap-south-1`) is the **selected development POC target** under a strict ₹0 / US$0 budget ceiling, not an approved production provider. No live connection, migration, Auth configuration, Storage bucket, or deployment has been performed by this change. Free-tier limits (including possible inactivity pause and lack of automatic backups/PITR/SLA) are accepted for synthetic development only; no upgrade is authorized. The new 027 role bootstrap is exercised only in disposable PostgreSQL CI; it is not yet a full Supabase schema migration. Production remains **NO-GO** until the provider decision record in `docs/20-provider-evaluation-and-synthetic-poc.md` is complete and independently reviewed.

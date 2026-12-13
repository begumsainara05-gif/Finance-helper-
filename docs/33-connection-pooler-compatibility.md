# Connection Pooler Compatibility

- Status: **engineering compatibility improvement implemented; provider and production connection mode not selected**
- Evidence checked: 2026-12-10 against current official Supabase and PostgreSQL documentation
- Scope: persistent FastAPI backend, Psycopg 3 async pool, transaction-local tenant authorization
- Data: synthetic PostgreSQL integration fixtures only

## 1. Decision

Keep the existing bounded application-side Psycopg pool. Do not hard-code a Supabase connection string, pooler hostname, port, database password or provider-specific environment variable.

For a future persistent FastAPI deployment, choose the connection endpoint according to the actual hosting network:

1. **Direct PostgreSQL** when the application host supports IPv6, or has an explicitly approved IPv4 path/add-on. Supabase documents direct connections as the preferred option for persistent backends.
2. **Supabase shared pooler — session mode (port 5432)** when the application host is IPv4-only and a persistent connection is needed. Session mode preserves normal session features and is documented as the alternative for persistent backends on IPv4-only networks.
3. **Transaction mode (port 6543)** only if the runtime is serverless/edge or the measured connection fan-out requires server-side transaction pooling, and only after driver and provider integration tests pass.

This is a conditional deployment decision, not a provider selection. Supabase remains a candidate because Mumbai is listed in its region catalogue; no project or account has been created.

## 2. What each pool does

- **Application-side pool:** the existing Psycopg `AsyncConnectionPool` in Finance Helper reuses a bounded number of client connections inside one FastAPI process. Current defaults are min 1, max 5, timeout 5 seconds; configuration is explicitly bounded.
- **Provider-side session pooler:** a server-side pooler assigns a database backend connection for the lifetime of a client session. It preserves session-level behavior but does not multiplex many idle clients onto one backend transaction-by-transaction.
- **Provider-side transaction pooler:** a server-side pooler assigns a backend connection only for the duration of a transaction. Session state must not be relied on across transactions.

The application pool and provider pooler solve different connection-management problems. If both are used, capacity must be sized across all FastAPI replicas and all provider-side limits. Do not assume the existing per-process max size of five is the global maximum.

## 3. Transaction-local authorization compatibility

The tenant authorization helper now uses only transaction-local state:

- `SET LOCAL ROLE finance_helper_identity_resolver`
- transaction-local `set_config(..., true)` for verified issuer and subject
- identity lookup under the restricted resolver role
- clear verified identity settings using transaction-local `set_config(..., true)`
- `SET LOCAL ROLE finance_helper_app` (no `RESET ROLE`)
- transaction-local user and organization context
- active membership and permission check
- protected SQL on the same connection before transaction exit

The previous `RESET ROLE` was removed. A session-scoped reset is unnecessary here and creates avoidable dependence on session semantics. The second `SET LOCAL ROLE` keeps the role transition scoped to the same transaction. PostgreSQL documents `SET LOCAL ROLE` as transaction-local behavior.

The integration suite now explicitly asserts that the effective role is `finance_helper_app` and that the current user and organization context match the synthetic authorized tenant.

**Important:** transaction-local SQL is a necessary compatibility property, not proof that the provider configuration is correct. The exact login principal must have the intended role-membership grants, and those grants must be tested using the selected provider's actual connection endpoint.

## 4. Driver considerations

Supabase documents that its shared transaction pooler does not support prepared statements. Psycopg 3 can automatically prepare statements after its configured threshold. If transaction mode is ever selected, configure the Psycopg connection/pool with prepared statements disabled (for Psycopg 3, `prepare_threshold=None`) and run the full integration suite through that exact endpoint.

Do not disable prepared statements pre-emptively for direct or session-mode connections. Keep the provider-specific driver configuration isolated and documented rather than changing the global default without evidence.

Transaction pooling also makes session-level features unsafe to depend on across transactions. Finance Helper's tenant identity, organization and role context must remain transaction-local. Do not add session-level `SET`, temporary tables spanning transactions, session advisory locks, `LISTEN/NOTIFY`, or assumptions about backend connection affinity to protected request flows without a separate compatibility review.

## 5. Required validation before selecting a mode

- Confirm the final hosting platform, network IP support, number of application replicas and expected concurrent requests.
- Obtain the exact connection URI from the provider console; never construct the pooler host or username manually.
- Confirm TLS verification settings and secret storage in the hosting platform.
- Create the least-privilege login principal and explicitly grant only the required membership in the resolver and application roles.
- Run the disposable PostgreSQL integration suite through the exact chosen endpoint, not only a local direct connection.
- Verify role switching, RLS, tenant context cleanup after commit and rollback, pool reuse, concurrent tenants, revoked membership and cross-tenant denial.
- If transaction mode is used, disable Psycopg prepared statements and verify no session-level feature is required.
- Load-test aggregate pool capacity across all application replicas and provider limits.
- Verify startup failure, connection loss, retry behavior, shutdown cleanup and operational monitoring.
- Re-check provider plan limits, region, data-processing terms, backups, restore behavior and total monthly cost.

No production role grants, provider credentials, database provisioning, migrations or live data are part of this change.

## 6. Official references

- Supabase — Connect to Postgres and choose a connection method: https://supabase.com/docs/guides/database/connecting-to-postgres
- Supabase — Connection pooling and limits: https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits
- Supabase — Disabling prepared statements for transaction mode: https://supabase.com/kb/troubleshooting/disabling-prepared-statements-qL8lEL
- PostgreSQL — SET ROLE and SET LOCAL ROLE: https://www.postgresql.org/docs/current/sql-set-role.html
- PostgreSQL — SET and transaction-local setting lifetime: https://www.postgresql.org/docs/current/sql-set.html

Re-check official documentation and the actual provider console immediately before deployment. Do not interpret this compatibility note as approval to create a paid account, provision infrastructure, process real taxpayer data, publish, or deploy.

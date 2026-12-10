# FastAPI Tenant Authorization Dependency

- Status: **reusable FastAPI dependency tested against the synthetic PostgreSQL POC; not attached to business routes**
- Data: fabricated users, identities, organizations, memberships and client rows only
- Depends on PR #13's same-transaction authorization helper

## Contract

Routes create the dependency with a fixed permission constant in server code, for example:

```python
authorized_client_read = require_authorized_tenant("clients.read")
```

The requested organization is supplied through `X-Organization-ID`. This value selects the organization being requested; it is not proof of access. The dependency requires a cryptographically verified `VerifiedIdentity`, obtains the configured pool from `app.state.postgres_pool`, and delegates identity mapping, active-membership validation, role authorization and transaction setup to `authorized_tenant_transaction()`.

The route must execute all protected SQL using `context.connection` from the yielded `AuthorizedTenantContext`. It must not open another connection, trust a browser-supplied user ID or role, or perform protected work after the dependency context ends.

## Fail-closed behavior

- Missing or incorrectly typed application pool: HTTP 503.
- Unmapped identity, missing/revoked membership or insufficient role: HTTP 403 with one generic response.
- Invalid organization identifier: HTTP 400.
- PostgreSQL driver errors and pool closed, timeout or overload conditions while entering the authorization transaction: HTTP 503 without exposing database details.
- The dependency permission must be one of the allowlisted permission identifiers; invalid server configuration fails during dependency construction.
- Exceptions from the protected endpoint are passed into the transaction context so the transaction rolls back. Normal dependency completion commits and releases the connection. Generator closure is treated as normal completion; task cancellation and endpoint exceptions are forwarded to transaction cleanup.

## Failure-mapping regression coverage

Unit tests exercise unmapped identity, inactive membership and insufficient permission as generic HTTP 403 responses. PostgreSQL driver errors and pool closed, timeout and overload exceptions are mapped to a generic HTTP 503 response. The tests assert that synthetic internal exception messages are not returned to the caller.

## Lifecycle regression coverage

The dependency lifecycle unit suite uses a synthetic authorization context and an unopened pool object; it does not connect to PostgreSQL. It verifies that normal completion and generator closure exit cleanly, while endpoint exceptions and task cancellation reach the transaction context with their original exception type and object. PostgreSQL integration tests separately cover transaction-local tenant context reset after commit and rollback, connection reuse and concurrent tenant isolation.

## Deliberate non-integration

This dependency is not wired into the reconciliation preview routes and does not create a production database pool. The current reconciliation endpoints remain stateless, development-only previews. The application has no selected identity/database provider, no production database principal or role grants, and no production schema migration.

Before attaching this dependency to a persistent business route, complete provider/pooler role-switch validation, create and review production migrations, configure the application lifespan to open/close the pool, provision least-privilege runtime role memberships, and run endpoint-level allow/deny, revocation, cross-tenant and concurrent-tenant tests against the selected provider. Do not use real taxpayer/customer data before those gates pass.

# Tenant Authorization Dependency Lifecycle Tests

- Status: **unit regression coverage added; CI validation pending**
- Data: synthetic identity, organization and authorization context only
- Scope: transaction cleanup behavior of the reusable FastAPI tenant authorization dependency

## Covered behavior

The unit suite substitutes a small transaction-context test double and uses an unopened PostgreSQL pool object. It never opens a database connection or performs tenant data access.

- Normal async-generator completion calls transaction exit without an exception, allowing the transaction context manager to commit and release the connection.
- Explicit generator closure follows the dependency's documented normal-completion path.
- An exception raised by the protected endpoint is forwarded to transaction exit with its original type, instance and traceback, allowing rollback.
- Task cancellation is forwarded to transaction cleanup rather than being mistaken for successful completion.

## Related integration coverage

The PostgreSQL integration suite separately exercises transaction-local tenant context reset after commit and rollback, pooled connection reuse, concurrent access by two synthetic tenants, and same-transaction identity/membership/permission enforcement. Those tests run against the disposable CI PostgreSQL service when configured.

## Security boundary

These tests do not prove production tenant isolation, provider-specific role grants, production pooler behavior, full route coverage or operational recovery. The authorization dependency remains infrastructure for the synthetic development POC and must not be treated as production approval.

## Validation

Run the complete backend unit and PostgreSQL integration suites through CI. Record the exact workflow result against the PR head commit; do not describe the tests as passed until the workflow completes successfully.

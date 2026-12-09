# Same-Transaction Tenant Authorization

- Status: **synthetic PostgreSQL authorization transaction helper; not connected to business routes**
- Data: fabricated identities, organizations, memberships and client rows only
- Depends on the verified-token foundation, restricted identity resolver, role policy POC and async PostgreSQL pool

## Transaction flow

`authorized_tenant_transaction()` keeps identity resolution, active-membership validation, role permission checking and the caller's protected SQL inside one PostgreSQL transaction:

1. Switch to the restricted `finance_helper_identity_resolver` role.
2. Set transaction-local verified issuer and subject from a `VerifiedIdentity` value produced by token verification.
3. Resolve exactly one internal user from `external_identities`.
4. Switch directly to the RLS-enforced `finance_helper_app` role with `SET LOCAL ROLE`; no session-scoped role reset is used.
5. Set transaction-local internal user and requested organization IDs.
6. Re-check active membership in that organization.
7. Check the requested permission using the database's `SECURITY INVOKER` permission function.
8. Yield the same connection to the protected operation; the caller must complete its SQL before leaving the context manager.

Any identity, membership or permission failure raises before the caller receives the connection context. The transaction rolls back and PostgreSQL clears local role and settings on exit.

## Permission contract

Only the permission identifiers defined in the current synthetic POC are accepted:
`org.members.manage`, `clients.read`, `clients.manage`, `reconciliation.read`, `reconciliation.run`, `imports.create`, `imports.manage`, `exceptions.read`, `exceptions.review`.

The database RLS policies independently apply the role permission to tenant tables. The helper's initial check is not a substitute for those policies; both gates are intentional.

## Tests

The disposable PostgreSQL 16 CI job tests:
- owner read access restricted to the selected organization;
- reviewer exception-review permission and denied import creation;
- cross-organization membership denial;
- revoked-membership denial;
- unmapped-identity denial;
- concurrent authorized transactions for different tenants.

## Remaining boundaries

- This is still a POC helper using the `finance_helper_poc` schema, not a production migration.
- No provider is selected, no database login principal is created, and no role-membership grant for a runtime login is provisioned.
- The runtime database principal must be explicitly granted membership in both non-login roles; test that exact role-switch behavior through the selected provider and pooler. The helper uses transaction-local role changes only, which is compatible in design with transaction pooling, but provider-specific behavior still requires a real integration test.
- The helper is not yet wired into FastAPI dependencies or business routes.
- Protected code must use only the yielded connection. Opening a second connection or performing the action after the context exits would break the same-transaction guarantee.
- No real taxpayer/customer data, credentials, production persistence or deployment is involved.

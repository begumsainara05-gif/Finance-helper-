# Complete Role Permission Matrix Integration Tests

- Status: **implemented in the synthetic PostgreSQL integration suite**
- Scope: verify the application authorization dependency and database permission catalog agree for every role and every supported permission.

## Covered roles

- Owner
- Admin
- Reviewer
- Preparer
- Viewer

## Covered permissions

The test iterates over the complete server-side `ALLOWED_PERMISSIONS` set, including organization membership administration, client read/manage, reconciliation read/run, import create/manage, exception read/review and audit read.

For each role, it asserts every granted permission succeeds through `authorized_tenant_transaction` and every ungranted permission raises `PermissionDeniedError`. It uses fabricated identities and organizations only.

## Why this matters

The database role catalog and the Python route permission allowlist are separate policy surfaces. This test detects drift between them, including accidentally granting audit visibility or import/reconciliation actions to the wrong role. The existing SQL RLS assertions remain a separate defense-in-depth check.

## Limits

This does not prove every route's object-level query is correct, test production database roles, or replace cross-tenant negative tests for every resource lookup, pagination, export, background task and revocation path.

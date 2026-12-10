# API Route Authorization Inventory

- Status: **implemented inventory with automated route-classification tests**
- Reviewed line: development stack through draft PR #45
- Data: synthetic fixtures only
- This is an engineering inventory, not a production security certification.

## Protected business routes

Every route below requires a cryptographically verified access-token identity, an explicit organization target, an active membership check, a server-selected permission and the same-transaction tenant authorization/RLS path.

| Method and route | Server permission | Allowed roles in the POC |
|---|---|---|
| GET `/api/v1/clients` | `clients.read` | Owner, admin, reviewer, preparer, viewer |
| POST `/api/v1/clients` | `clients.manage` | Owner, admin |
| POST `/api/v1/clients/{client_id}/archive` | `clients.manage` | Owner, admin |
| POST `/api/v1/imports` | `imports.create` | Owner, admin, preparer |
| GET `/api/v1/imports` | `reconciliation.read` | Owner, admin, reviewer, preparer, viewer |
| GET `/api/v1/imports/{job_id}` | `reconciliation.read` | Owner, admin, reviewer, preparer, viewer |
| POST `/api/v1/reconciliation/runs` | `reconciliation.run` | Owner, admin, preparer |
| GET `/api/v1/reconciliation/runs` | `reconciliation.read` | Owner, admin, reviewer, preparer, viewer |
| GET `/api/v1/reconciliation/runs/{run_id}` | `reconciliation.read` | Owner, admin, reviewer, preparer, viewer |
| GET `/api/v1/exceptions` | `exceptions.read` | Owner, admin, reviewer, viewer |
| GET `/api/v1/exceptions/{case_id}/comments` | `exceptions.read` | Owner, admin, reviewer, viewer |
| GET `/api/v1/exceptions/{case_id}/assignments` | `exceptions.read` | Owner, admin, reviewer, viewer |
| POST `/api/v1/exceptions/{case_id}/comments` | `exceptions.review` | Owner, admin, reviewer |
| POST `/api/v1/exceptions/{case_id}/assign` | `exceptions.review` | Owner, admin, reviewer |
| PATCH `/api/v1/exceptions/{case_id}/status` | `exceptions.review` | Owner, admin, reviewer |
| POST `/api/v1/exceptions/{case_id}/assignments/{assignment_id}/revoke` | `exceptions.review` | Owner, admin, reviewer |
| GET `/api/v1/audit-events` | `audit.read` | Owner, admin |

The role map comes from the synthetic permission catalog and the durable-workflow audit extension. `audit.read` is intentionally owner/admin-only. The complete role/permission matrix is also exercised through the application authorization transaction in [Complete Role Permission Matrix Integration Tests](57-complete-role-permission-matrix-integration-tests.md). `org.members.manage` and `imports.manage` exist in the database catalog for administrative/storage lifecycle work, but no current HTTP mutation route exposes those capabilities.

## Verified identity and organization discovery

| Method and route | Boundary |
|---|---|
| GET `/api/v1/auth/session` | Requires a cryptographically verified access-token identity; does not prove that the subject is linked to a Finance Helper account. |
| GET `/api/v1/auth/organizations` | Requires verified identity, development POC guard, internal issuer+subject mapping and active membership discovery. |
| GET `/api/v1/auth/organizations/{organization_id}/members` | Requires verified identity, active membership in the requested organization and owner/admin role; returns active member identifiers/labels only. |

There are no membership invitation, role-change, activation or revocation HTTP routes yet. Do not infer that `org.members.manage` means those workflows exist.

## Intentionally public development routes

| Method and route | Why public | Guard and limits |
|---|---|---|
| GET `/api/v1/health` | Process health only | Does not imply database readiness or customer-data availability. |
| POST `/api/v1/reconciliation/imports/preview` | Local synthetic CSV preview | Development-only environment guard, bounded request body and file size, strict CSV parser; no persistence. |
| POST `/api/v1/reconciliation/preview` | Local deterministic comparison preview | Development-only environment guard, bounded JSON body and record counts; no persistence. |

The preview routes do not accept authenticated tenant context and must remain development-only. Do not expose them as a production customer API without a separate authorization, rate-limit, privacy and abuse-control design.

## Automated route inventory

`tests/test_route_authorization_inventory.py` enumerates every `/api/v1` operation and fails if:
- a new route is added without an explicit classification;
- a business route loses its fixed server-side permission;
- a protected route no longer includes verified identity;
- an identity route loses token verification; or
- an intentionally public route unexpectedly gains/loses an auth dependency.

The dependency exposes read-only `required_permission` metadata for this test. Request parameters and headers cannot change it. The test does not replace negative database/API tests for every role, resource ID, pagination/count/export path or membership-revocation scenario.

## Defense-in-depth and production limitations

- Tenant-scoped operations use the server-resolved internal user and selected organization in one database transaction.
- PostgreSQL RLS repeats organization and permission checks; client-supplied user IDs, roles and organization headers are not authorization proof.
- The development-only persistence routes are disabled outside `FINANCE_HELPER_ENV=development`.
- The production provider, database roles/migrations, storage quarantine, malware scanning, retention/deletion, session revocation, monitoring and independent security review remain unapproved.

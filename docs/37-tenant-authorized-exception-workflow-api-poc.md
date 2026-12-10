# Tenant-Authorized Exception Workflow API (Development POC)

- Status: **development-only integration against the synthetic PostgreSQL POC**
- Scope: exception queue, case comments, assignment and status lifecycle
- Depends on: tenant identity/authorization POC and durable workflow schema POC

## Endpoints

Every endpoint requires a verified access token, an `X-Organization-ID` selector, fresh active-membership authorization and a server-selected permission. The route SQL executes inside the same transaction and RLS-scoped connection that performed authorization.

| Method | Path | Permission | Behavior |
|---|---|---|---|
| GET | `/api/v1/exceptions` | `exceptions.read` | Tenant queue with optional client/status filters and bounded pagination |
| GET | `/api/v1/exceptions/{case_id}/comments` | `exceptions.read` | Read case discussion |
| POST | `/api/v1/exceptions/{case_id}/comments` | `exceptions.review` | Add a bounded, nonblank comment |
| POST | `/api/v1/exceptions/{case_id}/assign` | `exceptions.review` | Assign to an active member of the same organization |
| PATCH | `/api/v1/exceptions/{case_id}/status` | `exceptions.review` | Move case among open, in_review, resolved and dismissed |

## Transaction and security behavior

- Case ownership is resolved from the tenant-visible exception row; callers cannot submit organization or client ownership.
- The assignment target must have an active membership in the authorized organization. A narrow, lock-protected `SECURITY DEFINER` predicate checks this without broadening the app role's self-only membership SELECT policy.
- Database constraints enforce case/client/organization consistency and at most one active assignment per case.
- Comment author and assignment actor are derived from the authorized transaction context.
- Comment, assignment and actual status-transition writes append audit events in the same transaction. Audit failure rolls back the operation.
- Repeating a status update is idempotent and does not create duplicate audit events.
- Viewer can read but cannot comment, assign or change status.
- Inputs reject unknown fields and invalid/blank values.

## Limitations

These endpoints return 503 outside explicit `FINANCE_HELPER_ENV=development` and use the experimental `finance_helper_poc` schema. They are not production migrations. Do not connect real taxpayer/client data. No production DB/provider, production identity provider, secure file storage, GST data mapping, CA-reviewed tax rules, backup/restore or production deployment exists yet.

The PostgreSQL CI tests use synthetic organizations, memberships, clients, reconciliation runs and exception cases. Migration 015 adds a narrowly scoped active-membership predicate; its assertion script verifies active/revoked/non-member behavior while proving the ordinary app role still sees only its own membership row. Passing them validates only the exercised POC paths; it is not production certification.

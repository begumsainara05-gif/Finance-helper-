# Tenant-Authorized Exception Review API (Development POC)

- Status: **development-only application integration against the synthetic PostgreSQL POC**
- Added: 2026-12-10
- Depends on: 007/009/011 identity and authorization POC, 013 durable-workflow schema POC, and the client API POC

## Endpoints

All endpoints require verified identity, an `X-Organization-ID` target and the same-transaction active-membership/role authorization gate. The organization and actor IDs used by SQL come only from the authorized server context.

| Method | Path | Permission | Behavior |
|---|---|---|---|
| GET | `/api/v1/exceptions` | `exceptions.read` | Tenant-scoped list with optional client/status filters and bounded pagination |
| POST | `/api/v1/exceptions/{id}/comments` | `exceptions.review` | Add a bounded review note |
| PATCH | `/api/v1/exceptions/{id}/status` | `exceptions.review` | Move an open/in-review case through the supported status lifecycle |
| POST | `/api/v1/exceptions/{id}/assign-to-self` | `exceptions.review` | Assign the case to the verified current user |

## Workflow and safeguards

- Exception rows are locked inside the authorized transaction before status or assignment changes.
- Supported states are `open`, `in_review`, `resolved` and `dismissed`. Resolved/dismissed cases are terminal in this POC; attempts to reopen return 409. Repeating the current state is idempotent.
- Comments are append-only and bounded to 4,000 characters. The audit event stores the comment ID, not the comment body.
- Self-assignment revokes any previous active assignment before inserting the new one. The row lock and partial unique index enforce one active assignment per case.
- Team-member selection is deliberately not implemented yet. Self-assignment avoids accepting an arbitrary user ID until a safe tenant-scoped active-member directory is added.
- Every successful comment, status change and first-time assignment appends an audit event in the same transaction. Failed audit writes roll back the associated operation.
- Viewer can list but cannot review, comment, change status or assign.

## Hard limitations

These endpoints return 503 outside explicit `FINANCE_HELPER_ENV=development` and use the experimental `finance_helper_poc` schema. They are not production migrations, tax determinations, or a production deployment. Do not use real taxpayer/client data.

The exception cases are currently seeded/created by the synthetic POC; the import and reconciliation workflows are not yet connected to durable application storage. No team assignment UI, membership directory, notification, SLA, attachment, production retention or backup process is implemented. No native GST file mapping or CA-reviewed tax rule is implied.

CI uses fabricated identities, memberships, clients, reconciliation runs and exception cases against disposable PostgreSQL 16. This validates the selected route/database invariants only.

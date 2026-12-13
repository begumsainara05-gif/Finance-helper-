# Tenant-Authorized Client API (Development POC)

- Status: **development-only application integration against the synthetic PostgreSQL POC**
- Added: 2026-12-10
- Depends on: the 007/009/011 identity and authorization POC plus 013 durable-workflow schema POC

## Endpoints

All endpoints require the verified access-token dependency and the `X-Organization-ID` selector. The selected organization is not trusted from the header: the same database transaction resolves the verified issuer/subject, maps it to an internal user, checks active membership and fixed server-side permission, then yields the RLS-scoped connection used by the route.

| Method | Path | Required permission | Behavior |
|---|---|---|---|
| GET | `/api/v1/clients` | `clients.read` | List tenant-visible clients; bounded limit/offset, literal name search, active/archived status filter and total count |
| POST | `/api/v1/clients` | `clients.manage` | Create a normalized client workspace |
| POST | `/api/v1/clients/{id}/archive` | `clients.manage` | Archive a client; repeated archive is idempotent |

Creation and first-time archive each append an audit event in the same transaction. If the audit insert fails, the client mutation rolls back. The actor and organization IDs are derived only from the verified, authorized transaction context. The API does not accept a client-supplied organization ID.

## Security properties exercised

- Unauthenticated identity verification remains a separate prerequisite.
- The organization header is only a requested target; membership and role are checked server-side.
- Every SQL statement uses the same authorized transaction and RLS-enforced connection.
- Viewer role can read but cannot create/archive.
- A user cannot select an organization without active membership.
- Audit writes are append-only and transactionally coupled to client mutations.
- Client names are bounded, normalized, and reject blank/extra fields.
- Pagination inputs are bounded.

## Hard limitations

This is intentionally a development-only POC endpoint set. Each route returns 503 outside explicit `FINANCE_HELPER_ENV=development`. It uses the experimental `finance_helper_poc` schema, not a production migration. Do not point it at real taxpayer/client data or enable it in a public deployment.

No production identity provider, customer onboarding, invitation flow, production database migration, backups, retention execution, secure file storage, GST format ingestion, or production deployment has been implemented. Client listing/creation/archival is now connected to the authenticated Clients screen. The frontend provides name search, active/archived filtering, bounded pagination, create and archive controls. Client create/archive controls are hidden for read-only roles, while the API remains authoritative. Import, reconciliation and reporting routes still have separate limitations. The API is not production-ready.

The PostgreSQL integration tests invoke the route operations with fabricated identities, organizations, memberships and client names in the disposable CI database. They use the real same-transaction authorization helper and RLS policies. The FastAPI authorization dependency and JWT verifier are covered separately by their own test suites; the client integration suite focuses on the route operations and SQL behavior.

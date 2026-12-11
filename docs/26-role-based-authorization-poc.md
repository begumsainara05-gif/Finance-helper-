# Role-Based Authorization — Synthetic PostgreSQL POC

- Status: **Experimental database proof of concept only**
- Date: 2026-12-10
- Depends on: tenant schema/RLS POC and provider identity mapping POC
- Data: fabricated users, organizations, clients, imports and exception cases only

## Provisional v0.1 role matrix

| Capability | Owner | Admin | Reviewer | Preparer | Viewer |
|---|---:|---:|---:|---:|---:|
| Manage organization membership | Yes | Yes | No | No | No |
| Read clients | Yes | Yes | Yes | Yes | Yes |
| Manage clients | Yes | Yes | No | No | No |
| Read reconciliation/import data | Yes | Yes | Yes | Yes | Yes |
| Create/manage imports | Yes | Yes | No | Yes | No |
| Run reconciliation | Yes | Yes | No | Yes | No |
| Read exception cases | Yes | Yes | Yes | No | Yes |
| Read audit history | Yes | Yes | No | No | No |
| Revoke exception assignments | Yes | Yes | Yes | No | No |
| Review exception cases | Yes | Yes | Yes | No | No |

This is an initial access model for the POC, not a final business policy. The application must separately authorize every endpoint, export, file, invitation, administrative action and background job. CA review is not represented by a database role unless explicitly designed and audited.

## Database implementation

- `001_tenant_schema.sql` constrains membership role labels to owner, admin, reviewer, preparer and viewer.
- `003_tenant_rls_policies.sql` establishes the app role, tenant RLS and baseline grants.
- `009_role_based_authorization.sql` adds a read-only role permission catalog and a `SECURITY INVOKER` function. It replaces broad tenant-member policies with per-action SELECT/INSERT/UPDATE policies.
- `010_role_based_authorization_assertions.sql` tests allowed and denied operations for viewer, reviewer, preparer and owner.
- CI runs the role authorization overlay before the RLS and role assertion scripts.

The permission function reads membership under the caller's membership RLS policy; it is not a privileged identity lookup and does not accept user or organization IDs as function arguments. It reads request context from transaction-local PostgreSQL settings. A production request path must set those settings only from server-verified internal identity and active membership, within the same transaction as tenant queries.

## Security limitations

This POC does not implement the FastAPI database connection or set transaction-local identity/organization context. It does not protect the current reconciliation preview API. It does not prove correct context handling under pooled/concurrent application requests, transaction rollback, async cancellation or background jobs.

The role matrix also does not yet cover every product action, and the POC does not implement membership invitations or role changes. Never use these SQL scripts as production migrations. Before a production rollout, require:
1. An explicit authorization inventory for every route and resource.
2. Server-side verified issuer+subject to internal-user resolution.
3. Active organization membership and role checks on every protected request.
4. Transaction-scoped tenant context on the same database connection.
5. Tests for pool reuse, concurrent tenants, membership revocation, stale sessions and every denied action.
6. Security review of grants, RLS policy ownership, migrations, audit events and recovery procedures.

No real taxpayer, customer, identity-provider or credential data is permitted in this experiment.

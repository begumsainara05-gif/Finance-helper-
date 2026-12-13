# PostgreSQL synthetic tenant-constraint POC

**Status: experimental draft only. Not a production migration.**

This isolated experiment checks a subset of the relational invariants described in:
- `docs/17-auth-database-architecture-decision.md`
- `docs/19-postgresql-schema-and-tenant-safety-plan.md`

## Safety boundary

- Use only a disposable local PostgreSQL database and fabricated records.
- Do not connect a production project, upload real taxpayer/business records, or put secrets in these files.
- This POC does not select Supabase, Neon, or any other provider.
- It does not implement production authentication, account linking, FastAPI authorization, file storage, retention, or backups.
- Passing these SQL checks does not prove application-level tenant isolation or secure provider integration.
- Do not integrate these scripts into the application's startup path or production migration chain.

## Automated order

The CI PostgreSQL 16 job applies:
1. `001_tenant_schema.sql`
2. `002_tenant_constraint_checks.sql`
3. `003_tenant_rls_policies.sql`
4. `009_role_based_authorization.sql`
5. `004_tenant_rls_assertions.sql`
6. `005_review_workflow_schema.sql`
7. `006_review_workflow_assertions.sql`
8. `010_role_based_authorization_assertions.sql`
9. `007_provider_identity_mapping.sql`
10. `008_provider_identity_mapping_assertions.sql`
11. `011_identity_resolver_role.sql`
12. `012_identity_resolver_assertions.sql`

All identities and records are synthetic.

## Provider identity mapping experiment

The 007/008 experiment replaces the initial single-provider subject field with an `external_identities` table keyed uniquely by `(issuer, subject)`, referencing one internal user. It supports multiple provider identities per internal user and prevents one external identity from mapping to two internal users. It deliberately does not use email for automatic account linking.

## Restricted resolver role

The 011/012 experiment creates `finance_helper_identity_resolver`, a NOLOGIN, NOSUPERUSER, NOBYPASSRLS role. It has SELECT-only access to the identity, membership and organization lookup tables:
- External identities are visible only for the exact transaction-local verified issuer+subject pair.
- Memberships are visible only when active and tied to the transaction-local internal user ID.
- Organization names are visible only where that user has an active membership.
- The resolver cannot read or write tenant business tables.
- The normal application role cannot read the global identity mapping table.

The Python repository in `backend/app/auth/repository.py` uses this role for provider-neutral identity and active-membership lookup. It is not connected to a FastAPI route. A real runtime login role, role membership grants, provider pooler behavior and same-transaction authorization for protected business operations remain unimplemented.

## Role authorization experiment

The 009/010 scripts add a narrow database-enforced role/action matrix:
- **Owner/Admin:** organization membership management and all POC actions.
- **Reviewer:** read permitted tenant data and review exception cases; no imports or client management.
- **Preparer:** read permitted tenant data, create/manage imports and run reconciliation; no exception review.
- **Viewer:** read-only access to the POC's client, reconciliation and exception data.

The permission lookup is a `SECURITY INVOKER` SQL function. It reads only the active membership visible to the caller under the membership RLS policy and a read-only permission catalog. The tenant-table policies separately enforce organization context and action permissions. The assertions test both allowed and denied operations.

This matrix is a provisional v0.1 access-control starting point, not a final product authorization specification. Before application integration, review every endpoint/action, including file access, exports, invitations, billing, audit logs and background jobs. Do not infer that the current FastAPI API is protected by this POC.

## What this proves—and does not prove

The POC demonstrates PostgreSQL issuer-scoped identity constraints, exact identity resolver RLS, active-membership visibility, tenant visibility, membership revocation behavior and role-specific access to a small set of synthetic tables.

It does **not** prove a live provider integration, email verification semantics, secure account linking, FastAPI route authorization, session lifecycle, invitation flows, production migration safety, backup restoration, or production tenant isolation. Those remain mandatory gates before any real data path is considered.

## Review workflow and append-only audit extension

The 005/006 scripts add run-scoped match results, case comments, append-only assignment events and append-only audit events. Composite organization/client/run/case references constrain related records to the same tenant and client. The ordinary application role receives SELECT/INSERT only on these new tables; the assertions verify that UPDATE and DELETE are unavailable on every table. Row-level security requires matching transaction-local organization and user context plus active membership.

These scripts run after the initial tenant RLS assertions and before 007 replaces the initial single-subject user field with issuer-scoped external identities. All records and identities are fabricated. This remains a disposable schema experiment, not an application migration or production authorization implementation.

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
6. `010_role_based_authorization_assertions.sql`
7. `007_provider_identity_mapping.sql`
8. `008_provider_identity_mapping_assertions.sql`

All identities and records are synthetic.

## Provider identity mapping experiment

The initial POC stores one temporary `identity_subject` on each internal user. The 007/008 experiment replaces that field with an `external_identities` table keyed uniquely by `(issuer, subject)`, referencing one internal user. This allows multiple provider identities per internal user and prevents one external identity from mapping to two internal users. It deliberately does not use email for automatic account linking.

The application role receives no direct access to this global identity mapping table. A future integration must verify the token first, derive issuer and subject only from verified claims, resolve the internal user server-side, and then independently verify active organization membership. Account linking requires a separate authenticated, user-confirmed flow.

## Role authorization experiment

The 009/010 scripts add a narrow database-enforced role/action matrix:
- **Owner/Admin:** organization membership management and all POC actions.
- **Reviewer:** read permitted tenant data and review exception cases; no imports or client management.
- **Preparer:** read permitted tenant data, create/manage imports and run reconciliation; no exception review.
- **Viewer:** read-only access to the POC's client, reconciliation and exception data.

The permission lookup is a `SECURITY INVOKER` SQL function. It reads only the active membership visible to the caller under the membership RLS policy and a read-only permission catalog. The tenant-table policies separately enforce organization context and action permissions. The assertions test both allowed and denied operations.

This matrix is a provisional v0.1 access-control starting point, not a final product authorization specification. Before application integration, review every endpoint/action, including file access, exports, invitations, billing, audit logs and background jobs. Do not infer that the current FastAPI API is protected by this POC.

## What this proves—and does not prove

The POC demonstrates PostgreSQL issuer-scoped identity constraints, tenant visibility, membership revocation behavior and role-specific access to a small set of synthetic tables.

It does **not** prove provider token verification, email verification semantics, secure account linking, FastAPI database integration, API authorization middleware, session lifecycle, invitation flows, production migration safety, concurrency behavior, backup restoration, or production tenant isolation. Those remain mandatory gates before any real data path is considered.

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
9. `011_identity_resolver_role.sql`
10. `012_identity_resolver_assertions.sql`
11. `013_durable_workflow_schema.sql`
12. `014_durable_workflow_assertions.sql`
13. `015_active_membership_predicate.sql` and its assertions
14. `016_persistent_import_reconciliation.sql` and its assertions
15. `017_organization_member_directory.sql` and its assertions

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

## Durable workflow schema experiment

The 013/014 pair adds synthetic-only tables and assertions for source-file metadata (not file bytes), import lifecycle metadata, run-scoped match results, exception comments, assignment history and append-only audit events. New tenant-owned tables use forced RLS and the existing role-permission catalog. Audit events are restricted to owner/admin reads and reject UPDATE/DELETE through a trigger. See `docs/35-durable-workflow-schema-poc.md` for exact scope and limitations. These tables are not connected to FastAPI routes and do not provide durable app workflows, private object storage, malware scanning, or production migrations.

## What this proves—and does not prove

The POC demonstrates PostgreSQL issuer-scoped identity constraints, exact identity resolver RLS, active-membership visibility, tenant visibility, membership revocation behavior and role-specific access to a small set of synthetic tables.

It does **not** prove a live provider integration, email verification semantics, secure account linking, FastAPI route authorization, session lifecycle, invitation flows, production migration safety, backup restoration, or production tenant isolation. Those remain mandatory gates before any real data path is considered.


## Restricted organization member directory experiment

The 017 migration adds one narrowly scoped resolver policy. An active owner/admin can see active member IDs and roles within the selected organization; reviewers, preparers and viewers retain self-only membership visibility. The policy does not expose email addresses or provider identity subjects. The corresponding assertion script checks owner visibility, revoked-member exclusion and reviewer self-only visibility. The application route additionally resolves the verified issuer+subject and checks the requested organization's active owner/admin role before returning member identifiers.


## Source-file metadata is not a quarantine implementation

The `source_files` table introduced in the durable-workflow schema POC is metadata-only. Its `scan_state` column does not prove a scan occurred and there is no object-storage adapter, scanner worker, immutable scan evidence, or authorized raw-file retrieval path. See [`docs/64-secure-file-ingestion-design.md`](../../docs/64-secure-file-ingestion-design.md) for the required design and release gates. Keep all imports synthetic-only; never mark a file clean manually or expose the metadata state as a security claim.

## Immutable scan-evidence ledger experiment

Migration `019_immutable_file_scan_evidence.sql` adds a synthetic-only append-only record shape for future scanner attempts. It adds `source_files.storage_object_version`, requires each attempt's expected version and SHA-256 to match authoritative source-file metadata, and prevents changing that object identity after evidence exists. It also requires the scanner-reported version and digest to match the expected identity for a `clean` verdict, records scanner/signature versions and timing, and rejects evidence UPDATE/DELETE. The table has forced RLS, no application-facing policies and no grants to `finance_helper_app`. PostgreSQL CI exercises these invariants.

Migration 020 adds the database-side atomic scan-result and retention lifecycle routines. Migration 021 adds a leased scanner outbox: an intake-only role enqueues quarantined files, the scanner worker claims bounded leases and receives exact immutable object metadata through a function, and result submission requires the current lease token. Evidence persistence and file-state transition occur in one transaction. Worker roles are NOLOGIN and receive no direct table privileges.

This is still not an external scanner/provider integration. No storage adapter, malware engine, cloud queue, worker compute, workload identity, credentials or clean-object parser/download path has been provisioned. The scanner queue is a PostgreSQL outbox and its metadata response is not a signed provider attestation. Keep all data synthetic-only.

Future scanner-worker contract: see `../../docs/65-scanner-worker-contract.md`. Migrations 019–025 are synthetic schema experiments and must not be applied to production.


Optional Python adapter code is under `backend/app/storage/`; one-job orchestration is under `backend/app/workers/file_scan_worker.py`. It is not wired into the API or deployed. The AWS S3 adapter is explicitly opt-in, requires workload identity and validates bucket privacy/versioning/KMS controls. ClamAV scan results are committed only through the lease-fenced database function. Migration 022 dead-letters jobs after five claimed attempts.


The dedicated scanner process entrypoint is `python -m backend.app.workers.run_file_scanner`. It must connect with a dedicated LOGIN service principal that can SET ROLE to the NOLOGIN scanner worker role; it verifies the effective role is not superuser/BYPASSRLS. See `../../docs/77-private-scanner-worker-deployment-runbook.md` for deployment gates. No service principal has been provisioned.


Migration 023 adds organization-scoped idempotency/source-type metadata to `source_files`. The development-only quarantine API inserts only `quarantined` records under the existing app-role RLS/permission policy. The separate intake dispatcher uses `finance_helper_intake_worker` to enqueue eligible files; it has no object-store or scanner credentials. CI applies migration 023 and asserts duplicate-key rejection and reviewer denial.


Migration 024 adds the orphan-reconciler NOLOGIN role and a SECURITY DEFINER predicate that checks whether an exact quarantine storage-key/object-version pair exists in `source_files`. The worker receives no direct table read access. PostgreSQL CI verifies the role boundary and exact-version matching.


Migration 025 adds the separate parser-worker role and a lease-fenced queue for source files only after a verified clean scan. The worker receives exact object identity via a narrow claim function and submits normalized rows through a SECURITY DEFINER completion routine. Import job, source records and uploader-attributed audit evidence are committed atomically. PostgreSQL CI asserts no direct parser-role table access and restricted function grants.


## Supabase-compatible runtime login role experiment

The `027_supabase_runtime_role.sql` and assertion pair model a dedicated API login suitable for a managed Supabase Postgres project:

- `finance_helper_api` is LOGIN but `NOINHERIT`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, and `NOBYPASSRLS`.
- It is a member of only `finance_helper_app` and `finance_helper_identity_resolver`; it is not a member of scanner, parser, lifecycle-owner, retention or compliance worker roles.
- It receives no direct schema/table/sequence grants. The backend must explicitly use `SET LOCAL ROLE finance_helper_identity_resolver` for the verified identity lookup and `SET LOCAL ROLE finance_helper_app` for tenant operations.
- The migration intentionally does not set a password. A runtime password must be generated and configured out-of-band; never place it in Git, chat, browser variables or logs.
- The assertion checks role flags, NOINHERIT behavior, membership, and the resolver/application table privilege boundary.

This is a provider-role compatibility experiment against disposable PostgreSQL, not proof of successful login to the live Supabase project. Supabase documents custom roles and the shared-pooler username format; the exact live endpoint, role password, and network connection still require a separate project-specific check.

The 027 role assertions are included in the PostgreSQL CI job after all schema/worker POC migrations and before the Python repository integration tests.


## Review workflow and append-only audit extension

The 005/006 scripts add run-scoped match results, case comments, append-only assignment events and append-only audit events. Composite organization/client/run/case references constrain related records to the same tenant and client. The ordinary application role receives SELECT/INSERT only on these new tables; the assertions verify that UPDATE and DELETE are unavailable on every table. Row-level security requires matching transaction-local organization and user context plus active membership.

The 005/006 scripts are an isolated alternative schema experiment. They intentionally define a different `match_results` shape from the later durable-workflow migration 013, so they MUST run in a separate disposable database and must never be applied in the same database as 013..027. CI creates a dedicated review-POC database, applies 001..006 there, and runs the assertions. The primary integration database applies 001..004 and then 007..027. All records and identities are fabricated. This remains a disposable schema experiment, not an application migration or production authorization implementation.

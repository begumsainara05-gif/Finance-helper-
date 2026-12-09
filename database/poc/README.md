# PostgreSQL synthetic tenant-constraint POC

**Status: experimental draft only. Not a production migration.**

This isolated experiment checks a small subset of the relational invariants described in:
- `docs/17-auth-database-architecture-decision.md`
- `docs/19-postgresql-schema-and-tenant-safety-plan.md`

## Safety boundary

- Use only a disposable local PostgreSQL database and fabricated records.
- Do not connect a production project, upload real taxpayer/business records, or put secrets in these files.
- This POC does not select Supabase, Neon, or any other provider.
- It does not implement authentication, authorization, row-level security, file storage, retention, audit logging, or production backups.
- Passing these SQL checks does not prove application-level tenant isolation.
- Do not integrate these scripts into the application's startup path or production migration chain.

## Run manually

1. Create a disposable PostgreSQL database using a local development installation.
2. Apply `001_tenant_schema.sql` with a PostgreSQL client.
3. Apply `002_tenant_constraint_checks.sql`.
4. Confirm four `PASS` notices and successful completion.
5. Confirm the test transaction rolled back; the test data should not remain.
6. Drop the disposable database when finished.

The test script expects the schema to be freshly created. To reset an existing disposable test database, manually drop the `finance_helper_poc` schema with `CASCADE` before reapplying the schema file.

## What this proves—and does not prove

The draft schema demonstrates composite organization/client foreign keys and organization-scoped idempotency constraints for a narrow import workflow. It also checks that source rows cannot be attached to an import belonging to a different client.

It does **not** prove RLS behavior, membership enforcement, API authorization, revocation, concurrency safety under real workloads, migration rollback/forward compatibility, backup restoration, or data retention. Those remain mandatory gates before any real data path is considered.


## Review workflow and audit extension

The synthetic POC is extended by `005_review_workflow_schema.sql` and `006_review_workflow_assertions.sql`. It adds run-scoped match results, case comments, append-only assignment events and append-only audit events. Composite tenant/client/run/case references prevent records from crossing organization or client boundaries. The ordinary application role receives SELECT/INSERT only on these append-only tables; UPDATE/DELETE are intentionally not granted. RLS policies require the active transaction-local organization and user context.

The CI PostgreSQL 16 job applies these scripts after the original tenant constraints and RLS assertions. All records and identities are fabricated. This remains a disposable schema experiment, not an application migration or a production authorization implementation.

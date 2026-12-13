# Durable Workflow Schema POC

- Status: **synthetic PostgreSQL experiment only; not application persistence or a production migration**
- Depends on: `database/poc/001_tenant_schema.sql`, 003 RLS, 009 role permissions, 007 identity mapping, 011 resolver role
- Added: 2026-12-10

## What was added

The 013/014 SQL pair extends the disposable PostgreSQL proof of concept with relational foundations for v0.1 workflows:

- **Source-file metadata:** tenant/client ownership, opaque private-storage key, SHA-256, bounded byte size, detected content type, quarantine/scan lifecycle and optional retention expiry. Raw bytes and public URLs are not stored.
- **Import lifecycle metadata:** source-file relationship, valid/invalid row counts, start/completion timestamps and constrained failure codes, while preserving organization-scoped idempotency.
- **Match results:** immutable run association, stable per-run result key, explicit classification, optional source-row references and structured difference metadata.
- **Exception comments:** case/client/organization ownership and author membership constraints.
- **Exception assignments:** case/client ownership, assigner and assignee membership constraints, lifecycle state and one active assignment per case.
- **Append-only audit events:** tenant-scoped event metadata, actor membership, JSON object payload, owner/admin-only read permission and a database trigger that rejects UPDATE/DELETE.

New tenant-owned tables have RLS enabled and forced. Policies use the existing transaction-local organization/user context and explicit role permissions. The CI PostgreSQL job applies 013 and executes 014 using fabricated identities and records.

## Important limits

This is a schema and policy experiment, not durable application functionality. FastAPI routes do not use these tables. There is no object-storage provider, upload quarantine service, malware scanner, import worker, database migration runner, transaction-safe business repository, backup/restore process or retention executor. The storage key is only metadata; it does not make a file private by itself.

The SQL does not establish CA-approved tax rules or native GST import mappings. Do not use real taxpayer data or connect a production database. Provider selection remains open. Any production schema needs review for migration rollback, concurrent idempotency, lifecycle transitions, retention/privacy, operational monitoring and complete endpoint authorization.

## CI acceptance coverage

The new assertion script checks:
- Cross-tenant client references are rejected for file metadata.
- Comment authors and audit actors must be organization members.
- Audit event UPDATE and DELETE are rejected by a trigger.
- Owner can read its own tenant audit events while viewer cannot.
- Viewer cannot create exception comments.
- Existing tenant and role authorization assertions continue to run before the new scripts.

Passing this synthetic suite is evidence for these selected SQL invariants only; it is not production certification.

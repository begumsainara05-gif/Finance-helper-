# PostgreSQL synthetic tenant-constraint POC

**Status: experimental draft only. Not a production migration.**

This isolated experiment checks a subset of the relational invariants described in:
- `docs/17-auth-database-architecture-decision.md`
- `docs/19-postgresql-schema-and-tenant-safety-plan.md`

## Safety boundary

- Use only a disposable local PostgreSQL database and fabricated records.
- Do not connect a production project, upload real taxpayer/business records, or put secrets in these files.
- This POC does not select Supabase, Neon, or any other provider.
- It does not implement production authentication, account linking, authorization, file storage, retention, or backups.
- Passing these SQL checks does not prove application-level tenant isolation or secure provider integration.
- Do not integrate these scripts into the application's startup path or production migration chain.

## Automated order

The CI PostgreSQL 16 job applies:
1. `001_tenant_schema.sql`
2. `002_tenant_constraint_checks.sql`
3. `003_tenant_rls_policies.sql`
4. `004_tenant_rls_assertions.sql`
5. `007_provider_identity_mapping.sql`
6. `008_provider_identity_mapping_assertions.sql`

All identities and records are synthetic. The mapping assertion transaction rolls back its inserted fixtures.

## Provider identity mapping experiment

The initial POC stored one `identity_subject` directly on each internal user. That is insufficient for a provider-neutral account model: the same subject string can exist under different issuers, and one person may deliberately link multiple providers.

The 007/008 experiment replaces that field with an `external_identities` table keyed uniquely by the pair `(issuer, subject)`, referencing one internal user. This allows multiple external identities per internal user while preventing one issuer+subject pair from being attached to two internal users. It deliberately does not use email for automatic account linking.

The application role receives no direct access to this global identity mapping table in this POC. A future integration must verify the token first, derive issuer and subject only from verified claims, resolve the internal user server-side, and then independently verify active organization membership. Account linking requires a separate authenticated, user-confirmed flow.

## What this proves—and does not prove

The POC demonstrates basic schema uniqueness and referential constraints for issuer-scoped identity mapping, in addition to the existing tenant constraint/RLS checks.

It does **not** prove provider token verification, email verification semantics, secure account linking, API authorization, membership revocation through FastAPI, session lifecycle, concurrency behavior, migration rollback/forward compatibility, backup restoration, or production tenant isolation. Those remain mandatory gates before any real data path is considered.

# Supabase development proof of concept

- Status: **Development-only scaffold; not production-approved**
- Branch: `feat/supabase-dev-poc`
- Date: 2026-12-09

## Purpose

Prove the initial Supabase Auth and PostgreSQL boundary using synthetic identities and records. This does not replace the existing stateless reconciliation preview and does not enable real customer data.

## Implemented scaffold

- `supabase/config.toml`: local Supabase CLI configuration; local email confirmation is disabled for test convenience only.
- `supabase/migrations/20261209000100_initial_tenant_foundation.sql`: organizations, memberships and clients; organization-scoped read policies; RLS enabled; browser role has SELECT only; no browser writes.
- `supabase/tests/001_tenant_rls.test.sql`: two synthetic users and two synthetic organizations, checking cross-tenant row isolation and read-only browser grants.
- `backend/app/core/supabase_auth.py`: asks Supabase Auth's `/auth/v1/user` endpoint to validate a bearer access token. This avoids locally accepting an unverified JWT.
- `GET /api/v1/auth/session`: identity-verification demonstration only. It does not check organization membership and must not be treated as authorization for client or financial records.

## Required local environment

Copy the variable names from `.env.example` when that file is available; never commit actual project URLs, keys, passwords or tokens. The backend needs:

- `SUPABASE_URL`: local Supabase API URL for local development, or an HTTPS project URL for a remote development project.
- `SUPABASE_PUBLISHABLE_KEY`: the project's publishable key. This is not a service-role/secret key.

Never place a Supabase secret/service-role key in frontend code, Vite variables, GitHub, issue comments, screenshots or test fixtures. Do not create or connect a remote project as part of this scaffold.

## Local validation workflow

A developer machine needs Docker-compatible container runtime and the Supabase CLI. Supabase's documented local workflow is:

1. Install the Supabase CLI and Docker-compatible runtime.
2. Run `npx supabase start` from the repository root.
3. Apply migrations with `npx supabase db reset`.
4. Run database policy tests with `npx supabase test db`.
5. Start FastAPI with the two environment variables set, then request `GET /api/v1/auth/session` with a locally issued bearer token.

The current Codespaces devcontainer does not install Docker or the Supabase CLI. This local database test workflow therefore requires a separate developer environment or a later reviewed Codespaces setup change.

## Security boundary and outstanding work

- No remote Supabase project is linked or provisioned.
- No Supabase secrets, publishable keys, user credentials or tokens are stored in this repository.
- No browser-side Supabase client or direct database writes are added.
- The session endpoint verifies identity only; it does not establish active organization membership, role, client scope or permission to access data.
- No organization provisioning/invites, role administration, write APIs, database connection pool, storage buckets, malware scanning, durable audit log, backups, restore drills, rate limits or production monitoring are implemented.
- RLS policies currently permit reads for active members only. Writes are intentionally unavailable to the browser role.
- The existing reconciliation preview endpoints remain development-only and are not yet protected by Supabase identity.
- The SQL test suite must be executed against the local Supabase stack before considering RLS behavior verified. GitHub Actions currently does not run a Supabase database container.

## Release gate

Do not use real taxpayer/customer data or deploy this configuration until a separate security review approves: membership lifecycle and immediate revocation; every API's tenant-scoped authorization; RLS tests against the exact database role/connection path; server-only write credentials; audit immutability; secure file quarantine and storage; retention/deletion; backup restoration; region/data processing; rate limits; monitoring; and CA-reviewed reconciliation rules.

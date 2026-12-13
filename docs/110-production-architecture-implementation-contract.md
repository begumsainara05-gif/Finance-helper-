# Production Architecture Implementation Contract — v0.1

**Status: IMPLEMENTATION SPECIFICATION — NOT DEPLOYED OR APPROVED FOR CUSTOMER DATA**  
**Baseline:** `beda3b0028e03ce3f6dedf8c6326245bf9d9bd70`  
**Evidence:** [main CI run 49169170461](https://github.com/begumsainara05-gif/Finance-helper-/actions/runs/49169170461), all four jobs passed on the exact merged commit.  
**Data policy:** fabricated/synthetic data only.

This document converts the known production gaps into an implementation contract. The selected **development-only** provider target is the existing Supabase Free project in Mumbai (`ap-south-1`), with a strict **₹0 / US$0 monthly ceiling**. This does not approve Supabase for production. No paid plan, compute, add-on, external service, payment method, hosted migration, or production persistence is authorized. See `docs/111-supabase-free-tier-zero-cost-guardrails.md`. Production provider selection and all production changes still require an accountable adult operator, budget approval and independent architecture/security review.

## 1. Current architecture boundary (verified in source)

The repository already contains useful, tested building blocks:
- FastAPI application lifespan and fail-closed production defaults in `backend/app/main.py`.
- Bounded async PostgreSQL pool and transaction-local tenant context in `backend/app/db/postgres.py`.
- RS256/ES256 OIDC/JWKS verification in `backend/app/auth/identity.py`.
- Restricted issuer+subject resolution and active membership/role checks in `backend/app/auth/authorization.py`, `repository.py` and `dependencies.py`.
- Private S3 quarantine adapter, scanner client and separate scanner/dispatcher worker contracts.
- Disposable PostgreSQL/Redis CI coverage for tenant RLS, role separation, async pool behavior, file lifecycle and worker queue boundaries.

These are **POC foundations**, not a production service. The following constraints are intentional and must remain:
1. PostgreSQL pool is opened by application startup only in explicit development POC mode.
2. Tenant persistence dependencies reject non-development mode.
3. Organization/team persistence routes remain development-only.
4. Scanner, intake dispatcher, object storage and database service principals have no production deployment configured by this repository.
5. Browser code must never receive database, service-role, scanner, storage or signing secrets.

Do not remove these guards or make them configurable with a simple boolean.

## 2. Required target topology

Keep a modular monolith initially. Do not introduce microservices unless an independently reviewed scale or isolation requirement justifies them.

- **Browser:** presentation only; OIDC authorization-code flow with PKCE through a selected provider; no privileged provider credentials and no direct writes to protected tables.
- **FastAPI API:** sole business authorization boundary; validates access tokens, resolves internal identity and current membership, performs tenant-scoped reads/writes, emits redacted request/audit events.
- **PostgreSQL:** relational system of record; separate non-login resolver and application roles; forced RLS; explicit grants; reviewed versioned migrations; transaction pooling compatibility proven against the chosen provider.
- **Redis:** shared rate-limit and revocation state only if selected and approved; TLS/authentication, bounded timeouts, outage behavior and multi-instance tests required.
- **Private object storage:** quarantine-first, versioned objects, public access blocked, encryption with managed keys, exact-version reads/deletes, short-lived download authorization.
- **Workers:** separate least-privilege identities for intake dispatch, scanning, import and retention/orphan reconciliation; bounded leases, idempotency and retry/dead-letter rules.
- **Operations:** private redacted logs, metrics/alerts, encrypted backups, tested restore, incident ownership and documented retention.

## 3. Identity and authorization contract

A protected request must follow this order:

1. Validate token signature against an allowlisted asymmetric algorithm and trusted JWKS; enforce exact issuer, API audience, expiry, not-before and bounded claims.
2. Resolve the exact verified `(issuer, subject)` pair to one internal user using the restricted resolver role. Never use email as the stable identity key.
3. Read the requested organization only as a target selector; do not treat a browser header, body field or token role claim as authorization.
4. Re-check active organization membership and permission from current database state for every protected operation.
5. Set transaction-local user and organization context, then perform the protected SQL on the **same connection and transaction**.
6. Enforce permissions again in database RLS/policies. Deny by default.
7. Ensure revocation and role downgrade take effect according to a documented, tested freshness policy. No stale browser cache may grant access.
8. Audit actor, organization, action, resource type, result and correlation ID without logging tokens, full file contents or unnecessary personal data.

The production login must be granted only the required non-login roles. It must not be superuser, table owner or `BYPASSRLS`. Prove this using the actual hosted runtime login and actual connection pooler. The CI-only role simulation is not provider acceptance.

## 4. Persistence integration sequence

Implement these as separate reviewed changes, in order:

### P0 — development target selected; production decision remains blocked
- Development POC target: existing Supabase Free project, Mumbai (`ap-south-1`), ₹0 / US$0 monthly budget ceiling.
- Verify the project remains on Free before any provider-side work. Do not add payment details, upgrade, enable add-ons, or create paid external services. Stop if a feature cannot fit the free allowance.
- This selection is not production provider approval. Production provider and region require separate data-residency, processor, contract, cost, backup and operational review.
- Define the supported connection mode and pooler behavior.
- Establish migration ownership, immutable migration history, pre-deploy checks, rollback/forward-fix policy and schema compatibility rules.
- Create a disposable synthetic staging environment separate from production. Never put credentials in GitHub or browser variables.

### P1 — production database adapter and lifecycle
- Add explicit typed runtime settings with production-safe TLS, bounded pool sizes/timeouts and startup failure on missing or invalid configuration.
- Open/close the pool under the FastAPI lifespan only after production readiness criteria are satisfied.
- Keep the existing development POC path distinct; do not silently reuse its schema or seed data.
- Add reviewed production migrations in a separate schema namespace. No automatic destructive migration at API startup.
- Require migration checksum/version verification and a deployment lock.
- Add tests for startup failure, shutdown cleanup, pool exhaustion, transaction cancellation and connection reuse.

### P2 — identity and protected route integration
- Wire verified identity and same-transaction authorization into each protected route through server-defined permissions.
- Inventory every API route, export, download, websocket (if introduced), background task and support action.
- Remove any route that reads/writes tenant data without the shared authorization dependency.
- Add negative tests for unknown identity, wrong issuer/audience, expired/revoked session, no membership, revoked membership, role downgrade, cross-tenant guessed IDs, filters, pagination and export.
- Add two-tenant concurrent tests to detect context leakage across pooled connections.

### P3 — file intake and processing
- Preserve quarantine-first behavior. Parser and reconciliation workers may read only an exact immutable object version after scanner approval.
- Validate size before buffering, file signature/content type independently, parser schema and row limits.
- Use generated storage keys; filenames are display metadata only.
- Separate API, scanner, import and retention identities. No worker may infer tenant scope from an untrusted queue payload.
- Persist immutable scan evidence and import lineage; fence every state transition by lease and object version.
- Test timeout, scanner outage, stale signature, duplicate delivery, lease expiry, poison files using benign fixtures, partial failure and exact-version deletion.
- Do not deploy a scanner or claim malware protection until provider-backed tests prove the actual configuration.

### P4 — operations and recovery
- Define RPO/RTO with the service owner before choosing backup frequency/retention.
- Encrypt database and object backups; test key recovery and access separation.
- Restore into a separate isolated environment and verify tenant constraints, RLS, audit lineage, object checksums and end-to-end synthetic reconciliation.
- Configure a private log sink, redaction, access review, retention, metrics, alerts and an adult-owned escalation rota.
- Run outage and incident tabletop exercises. Liveness is not readiness; readiness must fail closed when a required dependency is unavailable.

## 5. Required route and worker evidence matrix

A route is not production-integrated until its exact route and SQL path are listed and tested.

| Surface | Required authorization | Required same-scope evidence |
|---|---|---|
| Clients list/detail/create/update | active membership + fixed client permission | cross-tenant read/write and guessed-ID denial |
| Imports upload/status/list | active membership + import permission | quarantine, exact object version, scanner gate and idempotency |
| Reconciliation create/list/detail | active membership + reconciliation permission | deterministic results, source lineage and tenant boundary |
| Exceptions list/detail/review | active membership + exception permission | reviewer/owner role matrix and audit event |
| Audit history | active membership + audit permission | actor/tenant scoping and immutable event checks |
| Reports and exports | authorization at generation and retrieval | export tenant isolation, expiry and no public object access |
| Team/member administration | owner/admin permission | invite lifecycle, role downgrade, revoked membership |
| Intake/scanner/import/retention workers | distinct service identity and queue lease | tenant-bound payload validation, lease fencing, idempotency |
| Health/readiness | no tenant identity | no secret/provider diagnostics; readiness reflects required dependencies |

## 6. Release-blocking automated evidence

The exact production candidate commit must pass:
- backend unit and API tests;
- TypeScript, frontend interaction tests and production build;
- real-browser smoke tests;
- disposable PostgreSQL integration using the same migration files and role model intended for staging;
- actual runtime-role privilege tests (not only owner/superuser assertions);
- cross-tenant API, export, worker and object-access negative tests;
- scanner and import state-machine tests;
- dependency/security audit and full-history secret scan;
- migration forward/rollback or documented forward-fix rehearsal;
- reproducible artifact build and digest capture.

CI is necessary, not sufficient. Provider-specific, legal, CA, recovery and manual device evidence must be separately signed by qualified independent reviewers.

## 7. Independent review deliverables

- **Security architect:** threat model, provider-specific RLS/grant review, auth lifecycle, worker/storage design, penetration-test findings and retest.
- **Practicing CA:** signed source mapping and reconciliation-rule decision using only synthetic examples until privacy/security approval authorizes otherwise.
- **Privacy/legal counsel:** applicable law and commencement review, controller/processor roles, purposes, notices, processors, regions, retention, rights/grievance and breach workflow.
- **Accessibility reviewer:** Android Chrome, TalkBack, keyboard, zoom/reflow, contrast and touch-target report.
- **Adult business/service owner:** legal entity, provider/region, budget, support contact, incident owner, RPO/RTO and final release authority.

The implementation author cannot self-approve these independent gates.

## 8. Explicit non-goals

This contract does not authorize GST filing, ITC eligibility decisions, bank integrations, payment processing, AI agents, supplier messaging, real taxpayer data, production account creation or paid provider resources. v0.1 remains a comparison/workpaper aid for an explicitly approved standard CSV template only.

## 9. Exit criteria

Production architecture work is complete only when:
- provider and region are approved by the accountable owner;
- production migrations and runtime integration are implemented and independently reviewed;
- all protected routes and workers are covered by authorization inventory and negative tests;
- provider-backed synthetic staging passes;
- scanner/storage and backup restore are demonstrated;
- monitoring and incident exercises pass;
- CA, privacy/legal, security and accessibility reviewers issue scoped written decisions;
- the adult release owner signs a NO-GO/GO decision for the exact commit and artifact digest.

Until then, keep the service development-only and synthetic-data-only.

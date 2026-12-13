# Implementation Baseline — v0.1

## Status
Initial application foundation and development-only reconciliation preview APIs committed on `feat/v0.1-foundation`. The UI remains a prototype; the API validates a standard CSV template and compares canonical records without persistence. The overview and report metrics now derive from the latest in-memory reconciliation preview when one exists; before a run, sample dashboard figures are explicitly illustrative. The app is not production-ready.

## Stack decision
- React 18 + TypeScript for typed, component-based UI.
- Vite for a lightweight development server and production build.
- Lucide React for consistent interface icons.
- CSS design tokens and responsive styles; no heavy UI framework.
- Python + FastAPI for the modular-monolith API; pytest for backend tests.
- GitHub Actions runs frontend interaction tests, a Chromium Playwright smoke suite, npm dependency auditing, Python dependency auditing with pip-audit, a locked frontend production build, and backend tests on pushes and pull requests. Frontend installs use the committed npm lockfile with `npm ci`.
- A GitHub Codespaces devcontainer installs frontend and backend dependencies, starts FastAPI on private port 8000 and Vite on private port 5173, and proxies browser API requests to FastAPI.
- Backend/database/provider choices remain open pending a deployment and security review. The documented modular-monolith architecture remains authoritative.

## Current implementation
- Responsive application shell and navigation.
- Overview dashboard with synthetic practice metrics.
- Client list with local search.
- Two-file standard-CSV import, validation and staging preview connected to FastAPI.
- Stateless conservative reconciliation results with field-level differences, paginated classifications, downloadable CSV workpaper and a clearly labelled session-only recent-run list.
- Downloadable synthetic GSTR-2B and purchase-register fixtures.
- Exception queue with session-only status/notes; the latest completed reconciliation preview supplies its generated exception cases. Review status and notes survive in-app navigation but reset on refresh.
- Team assignment preview uses the latest preview's generated cases, with assignments held in app memory across navigation and reset on refresh.
- Reports workspace summarizing the latest in-memory reconciliation preview and exporting a result workpaper; an empty state appears before the first run.
- Settings preview with session-only preferences.
- Sidebar safety reminder now accurately toggles the demo notice; the overview period is presented as a static demo label rather than a non-functional data filter.
- File pickers are disabled during an active reconciliation request; changing either source file invalidates both old validation previews and the previous result.
- FastAPI health endpoint.
- Bounded standard-template CSV preview endpoint (4 MiB, 5,000 rows; no persistence).
- Stateless deterministic reconciliation preview with duplicate, exact, partial and one-sided missing categories.
- Backend tests for import validation, limits, production disablement, reconciliation classifications, baseline security headers, default API-docs disablement, malformed CSV handling and configured CORS allowlist behavior.

## Data and safety
All visible client names, GSTIN-like identifiers, invoice references and amounts are fabricated demonstration data. The CSV API accepts only the documented standard template and does not store submitted bytes or records; nevertheless, use synthetic fixtures only because the API has no authentication, tenant isolation, malware scanning or quarantine. Its conservative comparison is not CA-approved tax logic and does not determine ITC eligibility. The Reconciliation workspace is connected to these API endpoints through the Vite development proxy. It holds validated rows/results in browser memory only; nothing is persisted.

## Security baseline currently implemented
- API responses include no-store, no-cache, MIME-sniffing, framing, referrer and browser-permission headers.
- CORS uses an explicit origin allowlist, rejects wildcard configuration and does not reflect untrusted origins.
- Interactive API documentation and the OpenAPI schema are disabled unless the development environment is explicitly enabled.
- These are baseline hardening measures only; they do not replace authentication, authorization, tenant isolation, CSRF strategy for future cookie sessions, rate limiting, malware scanning, encrypted persistence or a production security review.

## Quality and architecture records
- `docs/17-auth-database-architecture-decision.md` compares database/authentication options and defines mandatory tenant-isolation invariants. PostgreSQL is the provisional data-model direction; no provider is selected.
- `docs/18-interaction-quality-gates.md` defines the control inventory, interaction acceptance criteria and release-blocking UI defects.
- Frontend interaction tests use Vitest 5.1.2, jsdom and React Testing Library. They cover navigation and keyboard activation, client search/filter composition, exception search/status/note persistence and keyboard-only note submission, assignments, settings, disabled actions, reconciliation success/error/reset, result pagination, stale-result invalidation on file replacement, and report CSV export encoding/formula neutralization.
- Playwright 1.65.2 runs Chromium browser smoke tests for desktop client filtering, 390px mobile navigation, keyboard-only exception note submission, and a real browser CSV download using synthetic API fixtures.
- `package-lock.json` is committed. CI uses `npm ci` and fails on moderate-or-higher npm advisories; the current audit reports zero vulnerabilities. The dependency tree is locked to Vitest 5.1.2 and Playwright 1.65.2.
- Chromium smoke coverage does not replace Firefox/WebKit testing, full responsive device testing, or assistive-technology conformance. Real browser tests use synthetic mocked API responses and do not verify the backend's live deployment.

## Next implementation sequence
1. Expand browser validation to Firefox/WebKit, more narrow viewport sizes, actual screen-reader/assistive-technology checks and live-backend integration after the API is safely deployable.
2. Confirm native GSTR-2B and purchase-register file formats with a CA-reviewed sample corpus.
3. Run synthetic-data proof-of-concepts for the shortlisted PostgreSQL/auth options; decide region, backup/recovery and operating costs.
4. Implement authentication, organization membership and tenant authorization only after the architecture decision is approved.
5. Implement secure quarantine, malware scanning, encrypted storage, durable import jobs and audit events.
6. CA-review rules and test precision/recall before enabling real business workflows.

## Scope exclusions
Automated GST filing, AI agents, banking integrations, payment holds/execution, supplier messaging and autonomous tax decisions remain excluded from v0.1.


## CI maintenance (2026-12-09)
- Updated GitHub Actions checkout, setup-node and setup-python to current Node 24-compatible major releases.
- Replaced the deprecated plain-httpx Starlette TestClient integration with `httpx2`.
- Follow-up CI passed frontend interaction tests, production build, Chromium browser tests and backend tests; npm audit reports zero vulnerabilities.


## Backend dependency audit gate (2026-12-09)
- CI installs the Python dependency auditor and runs `pip-audit -r requirements.txt` before backend tests. A known vulnerable resolved dependency now fails the backend job rather than relying only on frontend npm auditing.
- This is an advisory database check of the declared Python dependency graph; it does not replace dependency pinning, code review, runtime hardening or a production security assessment.

- The first Python dependency audit identified advisory PYSEC-2026-1845 in pytest 8.4.2; pytest was upgraded to the published fixed line (9.0.3+) and the audit remains a blocking CI gate. Confirm the latest CI result before treating the remediation as verified.


## Architecture preparation update (2026-12-09)
- Added `docs/17-auth-database-architecture-decision.md`: PostgreSQL remains the provisional relational model; Supabase and Neon remain candidates for synthetic-data proof-of-concept only. No provider or production data path is approved.
- Added `docs/18-interaction-quality-gates.md`: visible controls must be functional, explicitly disabled with a reason, or informational; automated interaction coverage and known browser/assistive-technology limits are recorded.
- Added `docs/19-postgresql-schema-and-tenant-safety-plan.md`: provider-neutral logical tables, composite tenant/client constraints, least-privilege request flow, private file lifecycle, migration sequence and cross-tenant blocking tests.
- These are design artifacts only. No database, authentication provider, object storage, production secrets or real-data upload path was added.
- Next gate: run isolated synthetic-data proofs of concept for Supabase Postgres/Auth and Neon Postgres plus a separately evaluated identity provider; compare region, JWT verification, RLS behavior through the actual FastAPI connection path, private storage, backups/restore, retention, quotas and total operating cost. Do not start persistent customer-data implementation until the ADR is formally resolved.


## Strict JSON boundary hardening (2026-12-09)
- Reconciliation JSON parsing now rejects duplicate keys at all nesting levels and rejects non-standard numeric constants (`NaN`, `Infinity`, `-Infinity`).
- Structured Pydantic request-validation errors are handled before generic JSON parsing errors so clients retain actionable schema feedback.
- Added regression coverage for duplicate top-level keys, duplicate nested invoice fields and all three non-standard numeric constants.
- These changes harden the development preview parser only; they do not make the endpoint authenticated, tenant-isolated or suitable for real taxpayer data. The latest feature-branch CI run (2026-12-09, run 48357696977) completed successfully, including backend tests, frontend interaction tests, production build, Chromium browser smoke tests and both dependency-audit gates.


## Production CORS default hardening (2026-12-09)
- Localhost CORS origins are now supplied only when `FINANCE_HELPER_ENV=development`.
- In production mode, an absent `FINANCE_HELPER_CORS_ORIGINS` produces an empty allowlist (deny all browser origins); deployment must explicitly configure exact trusted origins.
- Added a regression test for the production default. CORS is not authentication or authorization, and non-browser clients are not restricted by CORS.


## Synthetic PostgreSQL constraint experiment (2026-12-09)
- Added `database/poc/001_tenant_schema.sql`, an isolated draft schema for organizations, identity-subject references, memberships, clients, import jobs, source records, reconciliation runs and exception cases.
- Added `database/poc/002_tenant_constraint_checks.sql` with synthetic negative checks for cross-organization client references, duplicate organization-scoped import idempotency keys and source-record/import ownership mismatch.
- Added `database/poc/README.md` with disposable-database instructions and explicit non-production limits. The scripts are not wired into application startup or production migrations. GitHub Actions now runs them against an ephemeral PostgreSQL 16 service; the PostgreSQL job passed in run `48359610079`.
- This experiment demonstrates only selected relational constraints. It does not implement or prove authentication, authorization, RLS, tenant request context, concurrency, storage, retention, backups or recovery. Provider selection remains open; no real data or production persistence is approved.
- Before relying on this draft, run it in a disposable PostgreSQL instance, review the SQL with a database engineer, add automated migration tests and separately prove API authorization plus RLS using the actual FastAPI database role/connection path.

## Latest CI verification (2026-12-09)
- Feature-branch workflow run `48357696977` for commit `07973fc2f1b8ed36e344459a0502a9dfc6bad633` completed with conclusion `success`.
- Both jobs completed successfully: TypeScript/frontend build and interaction/browser checks; backend dependency audit and API tests.
- This verification applies to the commit tested by that run. The PostgreSQL POC files and documentation added afterward are not included in that CI run; they require a fresh workflow run.


## PostgreSQL POC CI integration (2026-12-09)
- Added a dedicated GitHub Actions job using a disposable PostgreSQL 16 container. It applies the draft schema and runs the four SQL constraint assertions with `ON_ERROR_STOP=1`.
- The job is isolated from the application backend and uses a CI-only test password; no external database, provider account, persistent service or customer data is involved.
- First PostgreSQL job result: success in workflow run `48359610079`. The overall workflow's frontend Chromium installation was still running when this note was recorded; do not infer the full workflow result from the PostgreSQL job alone.


## Provider evaluation plan (2026-12-09)
- Added `docs/20-provider-evaluation-and-synthetic-poc.md` with a current Supabase-versus-Neon comparison, provider-specific integration checks and 12 blocking synthetic-data POC gates.
- Refreshed ADR-001 against current official provider documentation. Supabase currently lists Mumbai; Neon currently lists Singapore but no India region. Both lock project region after creation, so region selection is a pre-data decision. This is not a legal compliance conclusion.
- Current free-tier comparison is not a production-readiness verdict: Supabase Free has no automatic backups and pauses projects after inactivity; Neon Free publishes a 6-hour instant-restore window. Restore/export drills and a documented recovery plan remain mandatory.
- Supabase RLS requires explicit grants and operation policies; privileged secret/service-role access bypasses RLS. The FastAPI request path must verify tokens and use a least-privilege database role with transaction-safe tenant context.
- No provider account, paid service, database project, credential, SDK or production persistence was created. The provider decision remains deferred; all future POC fixtures must be fabricated.


## Verified identity foundation (2026-12-10)

- Added a provider-neutral JWT/JWKS verifier in `backend/app/auth/identity.py` and protected `GET /api/v1/auth/session`.
- Added tests for signed-token acceptance, missing bearer credentials, missing provider configuration, wrong issuer/audience, expiry, empty subject and unsigned-token rejection.
- Added `PyJWT[crypto]` as the maintained JWT/JWK dependency.
- The verifier requires explicit JWKS URL, issuer and API audience and fails closed if they are absent. It restricts accepted algorithms to RS256 and ES256 and rejects token-supplied key URLs and critical JOSE extensions.
- This is identity verification only. It does not map external subjects to internal users, authorize organizations/clients/roles, issue or refresh tokens, implement email/password or Google OAuth, or protect the existing reconciliation preview endpoints.
- The provider remains unselected. No credentials, identity-provider account, email service, database, production deployment or real customer data was added.
- Next gates: run CI; review the implementation against the selected provider's official access-token format; then implement internal subject mapping and active membership authorization with database/RLS context before protecting persisted business workflows.

## Reconciliation explainability contract (2026-12-09)

- Added per-classification rule identifiers and explicit manual-review metadata (`requires_manual_review`, `review_reason`) while preserving the conservative invoice key and existing classification behavior.
- Duplicate candidates remain unpaired; their source-row references are normalized to ascending numeric order for stable review output.
- Added regression tests for duplicate ambiguity, exact-match rule metadata, partial-match review reasons and stable duplicate row ordering.
- The new metadata is not a confidence score and does not establish CA approval, ITC eligibility or production readiness. The API remains stateless, development-only and synthetic-data-only.

## API security, performance and scalability baseline

- Added [22 API Security & Performance](22-api-security-performance-and-scalability.md) as a requirements and acceptance-test baseline for access/refresh sessions, distributed rate limiting, database pooling/query discipline, latency measurement, observability and later horizontal scaling.
- The existing JWT/JWKS verifier is an access-token verification foundation only. Refresh sessions, internal subject mapping, membership/role authorization on business routes and revocation are not complete.
- The PostgreSQL pool/RLS integration tests exercise synthetic infrastructure paths; they do not mean business APIs are database-backed or tenant-protected.
- No distributed rate limiter, production telemetry, load-balancer deployment or load-test evidence is currently claimed. These remain release gates; all current API use remains development-only and synthetic-data-only.

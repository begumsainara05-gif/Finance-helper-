# Production Readiness Gap Audit

- Review date: 2026-12-12
- Reviewed branch: `test/production-readiness-gap-audit`
- Review scope: repository configuration, API startup/authentication, import persistence boundary, current release documentation and CI evidence.
- Result: **NO-GO for real customer or taxpayer data**.
- This is a repository-level engineering audit, not an independent penetration test, legal opinion, tax certification or deployment review.

## Verified current strengths

- The API fails closed when a configured PostgreSQL pool cannot initialize.
- Production API documentation/OpenAPI endpoints are disabled unless explicit development mode is set.
- Production CORS defaults to an empty allowlist; wildcard origins are rejected.
- Baseline no-store and browser security headers are applied.
- OIDC/JWKS verification requires configured issuer, audience, HTTPS JWKS outside local development, an allowed asymmetric algorithm, key ID, signature and required claims.
- Protected business APIs use server-derived tenant authorization and explicit organization scoping; cross-tenant regression work is covered by the preceding draft PR stack.
- CSV import persistence has request-size limits, parser validation, organization-scoped idempotency and does not retain original file bytes.
- Tenant-scoped POC dependencies now reject non-development environments before accessing the PostgreSQL pool; regression coverage exercises every server-defined tenant permission.
- CI on the current auth-test head passed all configured jobs (backend, PostgreSQL integration, frontend build/check and full-history secret scan).

## Additional fail-closed boundary verified

- Tenant-scoped API dependencies now reject requests outside explicit development mode before checking or opening the database pool.
- The guard applies centrally to every route using the server-side tenant dependency, including clients, audit, exceptions, persistent reconciliation and imports.
- The organization-directory endpoints independently reject non-development mode before pool access.
- These checks reduce accidental activation of synthetic persistence; they do not replace production authentication, database policy review or deployment controls.

## Blocking findings

### P0 — Identity and session lifecycle
- The token endpoint verifies an access token but does not provide a complete customer account lifecycle.
- Browser-side clearing on 401 is not server-side revocation.
- Provider logout, administrative revocation, recovery, verified onboarding/invitations and support processes are not production-complete.
- No provider has been selected and configured for a real production tenant.
- Required: provider-specific threat model, redirect allowlists, key-rotation drills, token/refresh policy, logout and revocation behavior, abuse controls, and independent review.

### P0 — Data protection and file handling
- Import persistence currently parses CSV content in the API request path and writes normalized rows; there is no private object-storage quarantine or malware-scanning pipeline.
- Original file bytes are not retained, which limits forensic reprocessing and may not satisfy customer retention requirements; retention must be designed explicitly, not assumed.
- Required: private storage, quarantine, content/signature validation, malware scanning, isolated parser execution, encrypted short-lived downloads, access audit, retention/deletion and orphan cleanup.
- Ensure taxpayer data is excluded from logs, analytics, URLs, crash reporting and support tooling.

### P0 — Production infrastructure and recovery
- No approved production database, hosting provider, region, secret manager, private object storage, or operational environment is evidenced by this repository review.
- Backup/restore, RPO/RTO, disaster recovery and incident-response drills are not evidenced.
- Required: select providers/regions, least-privilege runtime/database roles, TLS and encryption-at-rest verification, secret rotation, tested backups/restores, monitoring, alerting, rate limits, WAF/abuse protection and on-call ownership.

### P0 — Legal/privacy and tax-domain correctness
- Applicable Indian privacy/data-protection obligations, notices, controller/processor roles, contracts, retention, rights requests and breach procedures require qualified legal review against current law and commencement/rules.
- GST import formats and reconciliation rules need CA-reviewed versioned specifications and an independently reviewed test corpus, including amendments, credit/debit notes, duplicates, rounding and period boundaries.
- The product must not represent a match as proof of ITC eligibility, filing correctness or a legal/tax conclusion.

### P1 — Database and operational assurance
- Independently review every migration, RLS policy, grant, privileged resolver and production database role.
- Re-run tenant isolation tests with the exact production role, pooler and schema; test cancellation, exceptions, connection reuse and asynchronous/background work.
- Add migration forward/rollback rehearsals, operational audit controls, data export/deletion workflows, load/performance testing and accessibility/device testing.

### P1 — Security assurance and supply chain
- CI passing is not a substitute for independent threat modeling, penetration testing, dependency review, secret-management review and remediation of all critical/high findings.
- Add an explicit supported dependency-update process, SBOM/provenance where appropriate, deployment artifact integrity, environment separation and release approval evidence.

## Release gates (all required)

1. Named production owner and incident-response contacts.
2. Approved identity provider and completed account/session lifecycle.
3. Independent authorization/RLS review with zero unresolved critical/high findings.
4. Private quarantine and malware scanning for all customer files.
5. Approved database/storage/hosting regions, encryption, secrets and least-privilege roles.
6. Tested backups/restores and documented RPO/RTO.
7. Qualified Indian privacy/legal review and customer-facing notices/contracts.
8. CA-reviewed GST mappings and independently validated reconciliation corpus.
9. Monitoring, alerting, rate limits, abuse response and support access audit.
10. Full staging acceptance, load/accessibility/device tests and independent penetration test.
11. Exact release commit passes CI and signed-off release checklist.
12. Explicit owner approval before production deployment and before enabling real-data onboarding.

## No-go instruction

Keep the application in development/staging with synthetic fixtures only. Do not onboard customers, accept real GST/taxpayer data, enable production persistence or advertise production readiness until every P0 gate and the full release checklist are signed off. Do not remove existing fail-closed guards as a shortcut.

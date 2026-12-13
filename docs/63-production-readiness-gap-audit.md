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
- The legacy direct-import path parses CSV in the API request process and writes normalized rows; it remains development-only and is disabled whenever the optional quarantine adapter is configured.
- Optional code now exists for private S3 quarantine, immutable object versions, ClamAV scanning, a separate intake dispatcher, a leased scanner worker, clean-file parsing and a durable exact-version orphan-deletion journal. These components have synthetic integration coverage but are not deployed or provisioned; no bucket, KMS key, scanner daemon, worker identity or production runtime has been verified.
- Original bytes and normalized records have different retention/deletion paths. The orphan journal covers quarantine object versions only; it does not erase normalized rows, reconciliation results, audit events, exports, logs, caches or backups.
- Required: provision and independently verify private storage, KMS, scanner, isolated workers, production IAM/database roles, encrypted downloads, access audit, full data-class retention/deletion and orphan cleanup before any real-data use.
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


## 2026-12-13 implementation delta

Draft PR #90 added durable orphan-deletion evidence and lease-fenced exact-version cleanup. Draft PR #91 added membership-revocation, role-downgrade, cross-tenant import/source-file isolation, application-role privilege and append-only actor-attributed audit regressions. Its exact-head CI run 49031366000 passed all four required jobs: backend 305 passed / 55 skipped, PostgreSQL integration 55 passed, frontend 77 tests plus TypeScript/build and four Chromium checks, and full-history secret scan. npm audit reported zero vulnerabilities.

Draft PR #92 adds API-write throttling and untrusted forwarded-header regression coverage; its exact-head CI is pending at the time of this update.

The audit remains NO-GO for real customer or taxpayer data. CI and POC tests do not provision external identity, production Redis, a managed database, private storage/scanner, backup systems, monitoring, legal review, CA validation or independent security assessment. Preserve the development-only guards.

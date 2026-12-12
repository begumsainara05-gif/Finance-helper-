# Current Development Status and Production Release Gates

- Review date: 2026-12-13
- Reviewed development line: stacked synthetic implementation through scanner intake, orphan reconciliation and clean-file normalization workers (draft PRs #84–#88)
- Status: **development-only proof of concept; not production-ready**
- Data policy: **synthetic fixtures only**

## 1. What is implemented in the current development line

The active feature stack has progressed beyond the original stateless UI foundation. It now contains working code and automated tests for the following development paths:

| Area | Current implementation | Qualification |
|---|---|---|
| Frontend foundation | React, TypeScript, Vite, responsive workspace shell and shared interaction patterns | Development application |
| Identity | OIDC Authorization Code + PKCE browser flow; token verification endpoint; access token kept in React memory | Provider-neutral foundation; provider configuration and full account lifecycle are not production-approved |
| Organization access | Server-derived identity mapping, organization discovery, active membership and role/permission checks | Synthetic PostgreSQL POC; route-level checks are implemented for the development business APIs |
| Database | PostgreSQL schema, async pool lifecycle, transaction-local tenant context and connection-pooler compatibility tests | Provider not selected; no production database provisioned |
| Client workspace | Tenant-scoped list/search/filter/pagination, create and archive controls | Development-only synthetic data |
| Imports and reconciliation | Bounded standard CSV imports, organization-scoped serialized idempotency, normalized source records, reconciliation runs, deterministic results and source-row lineage | Original file bytes are not retained; native GST exports are not supported |
| Exception operations | Tenant-scoped queue, comments, status lifecycle, member assignment, paginated assignment history and auditable assignment revocation | Human-reviewed workflow; development-only |
| Audit history | Append-oriented event writes and restricted, read-only history views | Not a production audit/compliance certification |
| Reports | Saved run history, traceable result detail and formula-safe CSV export | Bounded development API and synthetic records |
| Overview | Organization-scoped dashboard using saved runs, clients and exception data | Read-only; explicit loading/error states |
| Upload UX | Empty/oversized/non-CSV selection checks, file metadata and mutual exclusion of preview/save actions | Browser checks are early feedback; backend validation remains authoritative |
| Team directory | Read-only authenticated organization member directory, restricted to owner/admin | Server enforces membership and role; invitations and role changes are not implemented |
| Browser session cleanup | OIDC error callback cleanup, 401 invalidation and temporary PKCE cleanup on sign-out/session exit | Local browser cleanup only; no provider-side logout or token revocation |
| Tenant-switch consistency | Stale-response guards for team, client, exception, report and persistent reconciliation workflows; selected-case detail mutations are isolated by request generation | UI data consistency defense; backend authorization and RLS remain authoritative |
| Route authorization inventory | Explicit route-to-permission inventory and automated test that every versioned API operation is classified | Does not replace route-by-route negative integration tests or independent security review |

The feature stack is intentionally kept on a development branch with draft pull requests. The default `main` branch has not been advanced by this work. Draft PRs are not equivalent to an approved release.

## 2. Validation evidence

The latest GitHub Actions results for the current development line report successful CI runs covering:

- Backend API and domain tests.
- Full-history secret scanning.
- PostgreSQL 16 migration/assertion and tenant/identity/async-pool integration tests using synthetic fixtures.
- Frontend TypeScript checks and interaction tests.
- Production-mode frontend build.
- Chromium browser smoke tests.

The recent stacked PRs #35–#46 report successful CI validation. PR #46 (route authorization inventory, workflow run #772) passed all four jobs. PR #47 (role permission matrix) passed all four CI jobs. PR #48 (exception assignment revocation and paginated assignment history) passed all four CI jobs in workflow run 48784350650. PR #49 (selected-case async response isolation) passed all four CI jobs in workflow run 48784720604; its latest workflow-configuration update also passed all four jobs in run 48785220135. PR #50 (paginated assignment-history UI) passed all four CI jobs in workflow runs 48785462077 and 48785653352. PR #51 (organization-scoped CSV import idempotency concurrency) passed workflow run 48787157562. PR #52 (HTTP upload-boundary regression tests) passed workflow run 48788041631. PR #53 (organization-scoped reconciliation-run idempotency concurrency) passed all four jobs in workflow run 48788308756: backend tests, PostgreSQL tenant/identity/async-pool integration, frontend TypeScript/build, and full-history secret scanning.

This evidence validates only the tested code paths and synthetic fixtures. It is not a penetration test, independent code review, legal opinion, tax-rule certification, provider recovery test or production-readiness approval. Re-run the complete checks against the exact release candidate after any material code, dependency, branch or deployment change.

## 3. Hard production blockers

The following work remains before a real customer pilot can be considered:

### Identity and account lifecycle
- Select and configure an identity provider with production-grade redirect allowlists, issuer/audience settings, key rotation and monitoring.
- Complete account registration/invitation, email verification, recovery, session revocation and support procedures.
- Review OIDC callback handling, logout behavior, token lifetime and provider-specific threat model.
- Verify that membership revocation takes effect on every protected route and asynchronous job.

### Database and tenant authorization
- Select the managed PostgreSQL provider, plan, region and connection mode using current evidence.
- Review every migration, RLS policy, database role, grant and privileged resolver path independently.
- Test the exact production connection role and pooler mode; prove transaction-local tenant context resets under errors, cancellation and concurrency.
- Run cross-tenant negative tests for every read, mutation, search, count, export, pagination and background task.
- Add migration rollback/forward rehearsals and production-safe operational monitoring.

### File security and privacy
- Implement private object storage, quarantine, content/signature checks, malware scanning, short-lived authorized downloads and orphan cleanup.
- Define retention, deletion, backup expiry, legal hold and data-subject request workflows.
- Prevent taxpayer information from appearing in logs, analytics, URLs, crash reports and support exports.
- Complete a qualified review of applicable Indian privacy/data-protection obligations and processor terms.

### Tax-domain correctness
- Obtain CA-reviewed mappings for each exact GST portal export format and version.
- Verify normalization, credit/debit note handling, amendments, period behavior, rounding, duplicate handling and edge cases against an independently reviewed corpus.
- Measure false positives/negatives and preserve rules-version provenance.
- Clearly separate comparison output from ITC eligibility, filing or legal conclusions.

### Reliability and operations
- Configure backups and complete an isolated restore drill with measured recovery objectives.
- Add monitoring, alerting, rate limits, abuse controls, dependency/security update procedures and incident response.
- Define support access, audit review, service limits, cost controls and disaster recovery.
- Complete accessibility, browser/device, performance and load testing.
- Obtain independent security review and resolve all critical/high findings.

## 4. Explicit no-go conditions

Do not onboard customers, accept real taxpayer data, enable production persistence or describe the service as production-ready while any of these conditions remains true:

- Provider, region, identity, storage and recovery architecture are not approved.
- Cross-tenant access tests or permission-revocation tests are incomplete.
- Private upload quarantine/scanning and retention/deletion controls are missing.
- Backup restoration has not been demonstrated.
- GST formats/rules have not received qualified CA review.
- Privacy, data-processing, terms and incident-response reviews are incomplete.
- Critical/high security findings remain unresolved.

A development setting that enables persistence is not a production deployment switch. Keep the development-only guard and synthetic-data policy in place.

## 5. Recommended engineering sequence

1. Extend negative API integration tests for every role, tenant boundary, object lookup, pagination, count and export path; verify membership revocation on every protected endpoint. Import and reconciliation idempotency now have serialized first-request paths, but cross-tenant and negative route coverage remains incomplete.
2. Complete provider-side session logout/revocation and account lifecycle flows; current browser cleanup is local only.
3. Harden import processing with content-signature validation, quarantine and malware scanning before any real file retention.
4. Complete provider comparison using current region, connection, storage, backup/restore, quota and total-cost evidence; do not provision paid infrastructure without an explicit decision.
5. Build repeatable restore, migration and incident-response drills using synthetic data.
6. Obtain CA review of supported file formats and reconciliation rules.
7. Complete independent security/privacy review and a controlled release checklist.

## 6. Scope that remains excluded

Do not expand v0.1 into automated GST filing, autonomous tax decisions, AI agents, payment execution/holds, banking integrations, supplier messaging or ERP replacement. Those require separate product, legal, privacy, security and operational approval.

## 7. Status language

Use these descriptions consistently:

- **Implemented:** code exists and is covered by relevant tests.
- **Development POC:** tested with synthetic fixtures; not approved for customer data.
- **Not implemented:** no working capability exists yet.
- **Production-ready:** may be used only after every applicable release gate is independently verified and explicitly approved.

At this review point, Finance Helper is a substantial development prototype with multiple integrated, tested workflows. It is not production-ready and must remain synthetic-data-only.

## 8. Additional release-gate work (2026-12-13)

The following draft PRs add regression evidence on top of the security POC branch:

- PR #80: protected-read pagination and malformed-filter HTTP boundary tests; all four required CI jobs passed on its recorded head.
- PR #81: shared Redis rate-limiter contract tests; all four required CI jobs passed on its recorded head.
- PR #82: streamed upload byte-limit and access-token logout/revocation lifecycle tests; all four required CI jobs passed on its recorded head.
- PR #83 (`test/tenant-revocation-and-release-operations`): adds real PostgreSQL integration tests for membership revocation on the next protected transaction, role demotion, and prevention of cross-organization role escalation. All four required CI jobs passed on commit `4fabf12f2fc4c1550b6e56fa17659f780a51b103`; the PostgreSQL integration job reported 49 passing tests. This validates the synthetic test suite only.

PR #83 also adds a static regression guard requiring every SECURITY DEFINER function in the POC SQL migrations to pin the trusted search_path and revoke PUBLIC execution. The guard passed in backend CI. Its SQL inventory is not a substitute for reviewing function ownership, grants, call graphs and runtime roles.

These are draft test/documentation changes. They have not been merged or deployed. Passing CI does not establish production readiness or independent security assurance.

### New operational review documents

- [Data lifecycle, retention and deletion runbook](69-data-lifecycle-retention-and-deletion-runbook.md): defines the data inventory, owner-approved retention schedule, deletion workflow, and required idempotency/tenant tests. It is a design specification, not an implemented deletion service.
- [Independent security review evidence matrix](70-independent-security-review-evidence-matrix.md): records the manual review scope, adversarial checks, finding severity and sign-off evidence required from an independent reviewer.
- [Incident response, backup and restore drills](71-incident-response-backup-and-restore-drills.md): provides synthetic-environment tabletop and restore-drill procedures. No production backup or restore has been performed.

### Additional review preparation documents


- [Accessibility, browser and device verification matrix](72-accessibility-browser-and-device-verification-matrix.md): defines manual Android, browser, keyboard and assistive-technology acceptance evidence. No manual device sign-off is implied.
- [Privacy notice and terms approval worksheet](73-privacy-notice-and-terms-approval-worksheet.md): captures product/legal facts and approvals required before publishing customer-facing legal documents; it is not itself a privacy notice or terms of service.

### Current release decision

**No-go for production data or customer onboarding.** The remaining blockers include provider-side account recovery and logout, production database/runtime-role review, private object storage and malware scanning, completed deletion/retention controls, provider-backed backups and a successful restore drill, qualified privacy/legal review, CA review of supported tax formats, accessibility/device testing, and independent security review.

Keep synthetic-only mode, development guards and draft PR status until the release owner has verified the exact deployment and all required sign-offs.

## 8. Infrastructure and file-security work added in the current stack

A provider-neutral scan-evidence validator now checks exact source-file identity, immutable object version, authoritative and scanner-computed SHA-256, positive clean verdict, scanner/signature metadata, signature freshness, timezone-aware timestamps, bounded scan duration and the existing 4 MiB object ceiling. Unit tests cover mismatched identity/version/digest, rejected or unknown verdicts, missing scanner metadata, stale/future signatures, naive timestamps, excessive duration and oversized objects.

This is a policy primitive only. It does not connect to object storage, run malware scanning, authenticate a worker, persist evidence, or authorize a state transition. The existing database quarantine guard remains in force, and no file can be promoted to clean or processed through this change.

A production infrastructure control-plane document now specifies environment separation, least-privilege identities, private storage and worker boundaries, immutable artifact promotion, secrets handling, database migration controls, budget/scale limits, monitoring and measurable release acceptance evidence. No cloud provider, region, paid resource, production secret or customer-data path has been selected or provisioned.

The implementation and its limitations are documented in `docs/74-file-scan-evidence-policy.md` and `docs/75-production-infrastructure-control-plane.md`. Production remains **no-go** until real provider adapters, scanner and queue workers, atomic state transition, legal/privacy approval, restore drill, independent security review and owner sign-offs exist.


## 8. Atomic file lifecycle and retention integration (2026-12-13)

A new synthetic-only PostgreSQL migration and assertion suite now implement the database-side lifecycle boundary:

- A dedicated NOLOGIN lifecycle-owner role owns the SECURITY DEFINER routines and has no BYPASSRLS capability.
- A scanner-worker role can execute only the scan-result routine; it cannot directly read or update source-file rows or the scan ledger.
- The scan-result routine locks the tenant-owned source file, verifies the exact immutable object version and digest, validates scanner identity/signature freshness/timestamps, appends evidence and changes the scan state in one transaction.
- New source-file rows must always start quarantined. State changes are rejected unless executed under the dedicated lifecycle function owner.
- A retention deletion outbox supports expiry enqueueing, bounded SKIP LOCKED leases, retries, lease-token fencing, provider receipt digests and all-version deletion confirmation.
- A separate compliance role places/releases legal holds; active holds block claim and completion.
- A separate intake role enqueues quarantined files into a PostgreSQL scanner outbox. Scanner workers claim bounded leases and receive only exact object metadata through a privileged function; result submission requires the active lease token and atomically records evidence, changes file state and completes the job. Scanner errors are retryable.
- The API role receives no privileges on the scan ledger, legal-hold table or deletion queue and cannot execute privileged lifecycle routines.

Migrations: `database/poc/020_atomic_file_lifecycle_and_retention.sql`, `database/poc/021_leased_scanner_work_queue.sql` and `database/poc/022_bounded_scanner_retries.sql`.
Assertions: `database/poc/020_atomic_file_lifecycle_and_retention_assertions.sql` and `database/poc/021_leased_scanner_work_queue_assertions.sql`.
Design and limitations: `docs/76-atomic-file-lifecycle-and-retention.md`.

These routines are database integration, not an end-to-end provider integration. The scanner, intake and retention roles are NOLOGIN; no provider worker has been provisioned. No object storage, malware scanner, external queue, KMS, secrets, deployment or backups have been configured. The retention completion routine consumes a provider receipt but does not itself delete bytes. It tombstones source-file metadata only; normalized records, reconciliation outputs, audit data, backups and other data classes are not erased by this POC.

The CI workflow now applies migrations 020–023 after migrations 001–019 and runs the new PostgreSQL assertions. Production remains **no-go** until real private storage and scanner adapters, a separately authorized clean-object parser path, external deletion worker, complete data-class deletion, approved retention schedule, provider/region and cost decisions, restore drill, independent security review, privacy/legal approval and accountable release sign-off are completed.


The current scanner code milestone includes an optional AWS S3 private-quarantine adapter, ClamAV INSTREAM client and one-job worker orchestration library. The worker is not a deployed service. A real least-privilege login, AWS workload role, private bucket/KMS key, ClamAV deployment/network policy, monitoring and restore/replay operations remain unprovisioned. Migration 022 bounds scanner retries to five attempts and dead-letters exhausted jobs.


A dedicated scanner process entrypoint now exists at `backend/app/workers/run_file_scanner.py`. It validates and assumes the restricted scanner database role, validates private S3 bucket controls, checks ClamAV health and polls the leased queue. It remains unconfigured and undeployed. See `docs/77-private-scanner-worker-deployment-runbook.md` for environment, IAM, network and operations requirements.


The development-only quarantine intake endpoint is wired to the optional S3 adapter. It records immutable object version/digest, idempotency metadata and a sanitized audit event without parsing. The legacy in-process parser is disabled whenever quarantine storage is configured. A separate database-only intake dispatcher enqueues work for the scanner worker. Migration 024 and the orphan reconciler add exact key/version registration checks before aged-object cleanup; migration 025 and the clean-file parser add a clean-only leased normalization path. These remain development POC components: no live bucket, credentials or worker runtimes exist, and upload compensation still needs durable orphan evidence and operational monitoring.


Migration 024 adds a dedicated non-superuser/non-BYPASSRLS orphan-reconciler role and a narrow exact key/version registration predicate. Migration 026 adds a durable orphan-deletion journal with first-seen grace, registration rechecks, bounded lease claims, retry/dead-letter handling, exact-version receipt digests and restricted function-only worker access. The worker now records inventory candidates before deletion and persists each result through the journal. This remains undeployed POC code; independent review and operational evidence remain required.


Migration 025 adds uploader identity, a leased clean-file import queue, a dedicated parser-worker role, bounded claims/retries and an atomic result routine. The separate parser process only reads exact immutable object versions after the database confirms a clean scan; it rechecks byte size and SHA-256, reuses the deterministic CSV parser, and atomically persists import history, normalized records, validation summary and uploader-attributed audit event. Parser queue tables and business tables are inaccessible directly to the parser role. This remains a synthetic POC; no external parser service, cloud identity or worker runtime has been deployed.


## Latest automated verification

- Clean-file parser stack head: `db5a26278f23ad4c6b65743db552dd97326967b8`.
- GitHub Actions: [run 49027195664](https://github.com/begumsainara05-gif/Finance-helper-/actions/runs/49027195664) — all four required jobs passed.
- Backend suite: 301 passed, 49 skipped.
- PostgreSQL tenant/identity/worker integration: 49 passed, including migrations 001–025 and parser queue assertions.
- Frontend: 11 test files / 77 tests passed; TypeScript/build and 4 Playwright browser checks passed.
- Full Git history secret scan passed.
- These results validate repository tests and synthetic database behavior only. They do not establish production security, provider configuration, legal compliance, restore readiness or physical-device accessibility.


## Durable orphan deletion journal milestone

Migration `026_durable_orphan_deletion_journal.sql` and its PostgreSQL assertion suite add durable evidence for quarantine orphan cleanup. The worker records candidates before deletion, observes a 24-hour first-seen grace period, rechecks exact object registration before claim and completion, claims bounded lease-fenced work, persists exact-version provider receipt digests, retries failures and dead-letters after five claims. Expired leases can be recovered. The orphan worker has no direct journal-table access.

The orphan worker now calls the journal functions rather than deleting directly after an inventory/reference check. CI applies migration 026 and exercises grace-period blocking, lease fencing, mismatched provider receipts, retry and successful journal completion with synthetic fixtures. Exact-head CI passed on commit `2a881befd2d4a43dfd0bfc611b45de3b61f436ff` in [run 49029825491](https://github.com/begumsainara05-gif/Finance-helper-/actions/runs/49029825491): backend 305 passed / 49 skipped, PostgreSQL integration 49 passed, frontend 77 tests and 4 Chromium checks passed, and full-history secret scan passed.

This is still a development POC. No cloud bucket, workload identity, database login, worker deployment, alerting or independent security review has been provisioned. The journal covers quarantine orphan objects only; it does not erase normalized records, reconciliation results, audit events, exports, logs, caches or backups. Production remains no-go and real taxpayer/customer data remains prohibited.


## 2026-12-13 latest security stack

- Draft PR #91 adds five PostgreSQL authorization regressions: membership revocation, role downgrade, cross-organization file/import isolation, application-role anti-escalation and actor-attributed append-only audit. Exact-head CI run 49031366000 passed all four required jobs (backend 305 passed / 55 skipped; PostgreSQL integration 55 passed; frontend 77 tests, TypeScript/build and four Chromium checks; full-history secret scan). npm audit: zero vulnerabilities.
- Draft PR #92 adds middleware boundary tests confirming API writes are throttled before route execution, 429 responses preserve security headers and untrusted X-Forwarded-For cannot select the rate-limit identity. Exact-head CI is pending.
- Keep PRs draft and unmerged. All tests use synthetic data.
- The release status remains NO-GO for production or real taxpayer data. External identity/account lifecycle, production database/Redis, private object storage/KMS/ClamAV, deployed worker identities, backup/restore, monitoring/on-call, legal/privacy approval, CA-reviewed reconciliation rules, independent penetration/security review and physical-device accessibility sign-off remain external gates.

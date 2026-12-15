# External Release Gate Execution Record — v0.1

**Status:** OPEN — no external/manual gate is represented as passed.
**Current repository baseline:** `518db0f14aa5ca8c21fc16698ade3af7aac16425`.
**Automated evidence:** PR #133 exact-head CI passed all four jobs (run [49526160245](https://github.com/begumsainara05-gif/Finance-helper-/actions/runs/49526160245)); the evidence-only follow-up PR #134 also passed all four jobs (run [49526668409](https://github.com/begumsainara05-gif/Finance-helper-/actions/runs/49526668409)).
**Data boundary:** synthetic fixtures only. No real financial/taxpayer/client data. No production release.

This file is an evidence ledger and runbook, not proof that an activity happened. A gate changes to PASS only after the named operator records the exact artifact, environment, commit, date, result and reviewer. Never put credentials, tokens, database URLs, customer data, screenshots containing personal information or private keys in this repository.

## Gate 1 — Manual Android and TalkBack accessibility

**Owner:** human tester on a physical Android device; independent accessibility reviewer for sign-off.
**Current result:** NOT RUN. GitHub/Chromium CI is not a physical Android or TalkBack test.

### Required execution
- [ ] Record device manufacturer/model, Android version, Chrome version, viewport, app commit and test date. Do not record device serial number or personal account details.
- [ ] Open the synthetic demo using the intended Android browser; verify no desktop-only layout or horizontal page overflow at narrow width.
- [ ] Test every sidebar item and mobile navigation open/close; verify selected state, page heading, breadcrumb and primary action stay synchronized.
- [ ] Test reporting-month picker across all 48 options, including previous/current/future month selection and India timezone month boundary.
- [ ] Test client search/status filter, team search/role filter, exception search/review note, reconciliation file selection/validation, reports and CSV export using synthetic fixtures.
- [ ] Verify disabled/unavailable actions are visibly and accessibly disabled and do not pretend to save/send.
- [ ] Enable Android TalkBack. Navigate from page start through skip link, landmarks, headings, navigation, filters, tables, dialogs and action buttons.
- [ ] Confirm each control has a meaningful accessible name, role, state and focus order; selected navigation exposes current-page state; status/error updates are announced; no keyboard/TalkBack trap occurs.
- [ ] Test text scaling/display size, portrait orientation, focus visibility, contrast in light/dark themes where supported, and touch target usability.
- [ ] Record each failure with sanitized reproduction steps; fix and rerun on the exact candidate commit.

**Evidence required:** completed checklist, sanitized screenshots/video only where useful, issue links for defects, tester identity/role, device/browser versions, exact commit, date and independent reviewer outcome.
**Pass condition:** no unresolved critical/high accessibility blocker; all listed flows and TalkBack checks pass. Otherwise FAIL or CONDITIONAL, never silently PASS.

## Gate 2 — Live provider-backed synthetic staging

**Owner:** authorized adult infrastructure operator.
**Current result:** NOT VERIFIED. CI uses disposable local PostgreSQL/Redis containers, not a hosted provider.

### Preconditions
- [ ] Adult owner approves provider, region, data location, subprocessors, contract terms, cost ceiling and a disposable staging-only environment.
- [ ] Confirm provider free-tier limits and billing status directly in provider console. Do not add payment details, upgrade, create paid add-ons or exceed the approved zero-cost ceiling.
- [ ] Use synthetic-only identities, organizations, CSVs and fixtures. Keep secrets in the provider/deployment secret manager; never paste them into chat, issues, PRs, logs or source files.
- [ ] Obtain independent architecture/security review before any staging path is treated as security evidence.

### Acceptance
- [ ] Confirm exact deployment commit and immutable environment/configuration record.
- [ ] Verify TLS, strict CORS origins, callback/redirect allowlists, issuer/audience validation, signing-key rotation and session expiry/revocation.
- [ ] Verify least-privilege runtime DB roles are not superuser, table owner or BYPASSRLS; prove actual hosted pooler behavior.
- [ ] Verify tenant isolation for list/detail/create/update, filters, pagination, exceptions, audit, exports, background jobs and guessed IDs across two synthetic tenants.
- [ ] Verify startup/readiness fails closed when required dependencies are unavailable.
- [ ] Verify private object storage, quarantine-first upload, immutable object versions, scanner approval gate, exact-version reads/deletes, worker identities, queue lease fencing and idempotent retries.
- [ ] Execute the complete [synthetic staging acceptance plan](105-synthetic-staging-acceptance-plan.md) and record actual results in [provider-backed staging evidence](106-provider-backed-staging-evidence.md).

**Pass condition:** all acceptance cases pass against the actual selected provider and deployment; no P0/P1 security finding; cleanup of disposable resources is evidenced. CI POC results do not satisfy this gate.

## Gate 3 — Production database and tenant isolation

**Owner:** backend architect/engineer and independent security reviewer; adult service owner approves any production decision.
**Current result:** BLOCKED — development POC only.

- [ ] Do not point production to the current POC database or enable development mode in a public deployment.
- [ ] Implement separate production database adapter/settings and FastAPI lifespan pool lifecycle; fail startup for missing/invalid settings.
- [ ] Implement reviewed immutable production migrations, migration lock/checksum/version checks and rollback/forward-fix policy.
- [ ] Resolve verified OIDC issuer+subject to internal user; do not use email as stable identity.
- [ ] Re-check active membership and server-side permission on every protected request; establish transaction-local tenant/user context and run protected SQL in the same transaction/connection.
- [ ] Enforce RLS and least-privilege roles at database layer; prove runtime login is not owner/superuser/BYPASSRLS.
- [ ] Inventory and integrate every protected route, export, file download, worker and support action; deny by default.
- [ ] Add hosted-provider integration tests for cross-tenant reads/writes, revoked membership, role downgrade, concurrent pool context leakage, pagination, exports and failure recovery.
- [ ] Independent reviewer signs the exact commit and provider-specific evidence.

**Pass condition:** production implementation exists, reviewed and tested against actual provider/pooler. Configuration-only activation is prohibited.

## Gate 4 — Secure file storage and scanner acceptance

**Owner:** authorized infrastructure operator and independent security reviewer.
**Current result:** NOT VERIFIED against a real provider.

- [ ] Deploy isolated staging-only private storage with public access blocked, encryption, versioning and least-privilege identities.
- [ ] Prove quarantine-first upload; parser/reconciliation workers cannot access an object before scanner approval.
- [ ] Prove scanner outage, timeout, stale verdict, duplicate delivery, lease expiry, object-version mismatch and poison-file handling fail closed.
- [ ] Verify size limits before buffering, file signature/content validation, row/schema limits, generated storage keys and safe display filenames.
- [ ] Verify exact object-version deletion, orphan cleanup and audit lineage.
- [ ] Run benign synthetic fixtures and approved harmless scanner test fixtures only; do not upload malware or real confidential documents.
- [ ] Record provider configuration, scanner version/policy, sanitized evidence and independent review.

**Pass condition:** actual provider-backed tests demonstrate all lifecycle controls. A scanner client or mock alone is not acceptance evidence.

## Gate 5 — Backup restoration and monitoring/incident drills

**Owner:** adult service owner and infrastructure operator; independent reviewer witnesses.
**Current result:** NOT PERFORMED.

- [ ] Adult owner approves RPO, RTO, backup retention, restore cadence and operational contacts before configuring backup services.
- [ ] Configure encrypted database and object backups; document key recovery and separation of duties.
- [ ] Restore a synthetic backup into a separate isolated destination; never overwrite production or use real data.
- [ ] Verify row counts, foreign keys, tenant scope/RLS, audit lineage, object versions/checksums, encryption-key recovery and end-to-end synthetic reconciliation/export.
- [ ] Measure actual recovery point and restore duration against approved targets.
- [ ] Configure private redacted logs, metrics, alerts, access review, retention and adult-owned primary/backup on-call contacts.
- [ ] Exercise synthetic database, Redis, storage, scanner, backup and suspicious-access alerts; record detection, escalation, containment, credential rotation and resume authorization.
- [ ] Destroy disposable restore destination and temporary identities; record cleanup.

**Pass condition:** witnessed restore and incident/alert exercise reports with measured results, cleanup evidence and owner/reviewer sign-off.

## Gate 6 — Independent Chartered Accountant validation

**Owner:** independent practicing Indian Chartered Accountant.
**Current result:** NOT COMPLETED.

- [ ] CA reviews `docs/96-ca-reconciliation-validation-workbook.md`, `docs/107-ca-review-session-agenda.md`, exact CSV templates and parser/ruleset version.
- [ ] CA decides field mapping, matching keys, normalization, duplicates, rounding/precision, credit/debit notes, amendments and period boundaries.
- [ ] CA reviews manual-review categories and all customer-facing descriptions; confirm app does not claim GST filing, ITC eligibility or government verification.
- [ ] Agree acceptance metrics/thresholds before final evaluation.
- [ ] Record signed approve/conditional/reject/out-of-scope decisions, scope limitations, ruleset version, date and exact commit.

**Pass condition:** written independent CA review for the exact behavior and commit. AI-generated analysis or repository tests cannot substitute for CA approval.

## Gate 7 — Indian privacy/legal review

**Owner:** qualified Indian privacy/legal counsel and adult business owner.
**Current result:** NOT COMPLETED.

- [ ] Complete `docs/97-data-protection-and-retention-register.md` using actual data flows, purposes, controller/processor roles, vendors, regions, retention and deletion behavior.
- [ ] Counsel reviews `docs/73-privacy-notice-and-terms-approval-worksheet.md` and determines applicable Indian law/rules and commencement/transition obligations from current authoritative sources.
- [ ] Review notice, terms, processor agreements, user rights/grievance workflow, breach escalation, deletion/legal-hold behavior and support contact.
- [ ] Adult owner confirms legal entity, public operator identity, support/grievance contact and contractual authority.
- [ ] Do not invent a legal entity, address, email, lawful basis, retention period, provider, certification or compliance claim.
- [ ] Counsel provides written approval or a remediation list tied to the exact deployed service and commit.

**Pass condition:** qualified counsel's written review plus adult owner approval. A template or generated policy is not legal approval.

## Gate 8 — Release authorization

**Owner:** responsible adult business owner/release authority; independent security and domain reviewers provide evidence.
**Current result:** NOT APPROVED.

- [ ] All prior gates have PASS evidence; no unresolved critical/high defect.
- [ ] Exact commit, build artifact checksum, deployment configuration and rollback plan are frozen.
- [ ] Independent security review, CA review, legal/privacy review, staging acceptance, restore report, monitoring exercise and Android/TalkBack report are attached.
- [ ] Adult owner confirms support, incident response, budget, provider contract and customer-facing scope.
- [ ] Signed release decision records scope, date, commit, artifact checksum, reviewers, residual risks and rollback authority.

**Pass condition:** explicit signed approval by the responsible adult for the exact commit and artifact. Until then: NO-GO, synthetic data only.

## Evidence record template

For each gate, record:
- Gate ID and result: NOT RUN / BLOCKED / FAIL / CONDITIONAL / PASS
- Exact commit SHA and artifact checksum (if applicable)
- Environment/provider/region and configuration version (never secrets)
- Operator/reviewer role; date/time; test case IDs
- Passed/failed/blocked cases and sanitized defect links
- Evidence URL with access controls; cleanup result
- Residual risks and explicit approval/decision

**Never change a gate to PASS based on a plan, checklist, mocked CI service, assumed device test, or unsigned approval.**

# Finance Helper v0.1 — Release Operator Handoff

**Decision: NO-GO for production and real financial data.**  
**Repository baseline:** `8568b661f97b36e9e74aa540b67dd978467315ea`  
**Latest automated CI:** [49163884925](https://github.com/begumsainara05-gif/Finance-helper-/actions/runs/49163884925), 4/4 jobs passed.  
**Purpose:** turn the remaining external release gates into a safe, ordered handoff for the accountable adult business owner and qualified reviewers.

This document is an execution plan, not an authorization. It does not provision infrastructure, create accounts, spend money, configure production credentials, migrate a live database, publish legal terms, or approve use with customer data. The current product remains synthetic-data-only.

## 1. Non-negotiable safety boundary

- Do not upload taxpayer, bank, payroll, client, employee or other confidential financial data.
- Do not paste credentials, tokens, private keys, database URLs, provider exports or personal identifiers into ChatGPT, GitHub, issues, PRs or source files.
- Do not enable `FINANCE_HELPER_ENV=development` in a public or production deployment. The development persistence and organization-directory paths are deliberately not production paths.
- Do not change the production fail-closed defaults to make a demo appear to work.
- Do not create paid provider resources or accept contractual, billing, privacy or customer obligations without the responsible adult business owner.
- No child/minor should be made the legal contracting party, production administrator, data controller, security on-call owner or approver of customer-data processing.

## 2. Critical architecture finding — production persistence is not wired

The current `backend/app/db/postgres.py` module provides a bounded pool and transaction-local tenant context, but its module contract explicitly says it is infrastructure only and is not wired into production application startup or routes. `backend/app/main.py` opens the PostgreSQL pool only when explicit development POC mode is enabled. Organization directory routes independently reject non-development mode.

Therefore:
- Passing CI does not mean production API persistence is ready.
- A hosted database URL, OIDC issuer and Redis URL are not sufficient to make the application production-ready.
- Do not flip an environment variable or connect a production database to the current POC.
- A new production integration project is required: identity-to-internal-user mapping, fresh membership/role checks, provider-specific database roles and grants, transaction-scoped tenant context on every query, migration ownership, startup/shutdown lifecycle, export/worker isolation, and full negative integration tests against the chosen provider and pooler.
- This architecture work must be independently reviewed before any production deployment.

## 3. Ordered owner/reviewer work plan

### Gate A — accountable ownership and scope

**Owner:** responsible adult business owner.  
**Required output:** named legal entity/operator, service owner, budget ceiling, support owner, incident commander, release authority and product scope.

- [ ] Confirm legal entity and authority to operate the service.
- [ ] Confirm intended users and supported CSV-only scope.
- [ ] Confirm no GST filing, ITC determination, banking integration, payments, AI agent or supplier messaging is in v0.1.
- [ ] Approve provider evaluation and a maximum staging spend before any paid resource is created.
- [ ] Name adult primary/backup operational contacts and independent reviewers.
- [ ] Confirm whether any intended users or data subjects may be minors; obtain counsel guidance before serving them.

### Gate B — independent architecture/security review

**Owner:** independent security engineer/architect.  
**Required output:** written threat model, architecture review and remediation report against the exact commit.

- [ ] Review OIDC provider choice, callback allowlists, issuer/audience, key rotation, token expiry, logout/revocation, recovery and account lifecycle.
- [ ] Review identity mapping, organization membership and role downgrade/revocation semantics.
- [ ] Review production database integration gap described in Section 2.
- [ ] Review provider-specific RLS, runtime role privileges, transaction-pooler behavior, migrations and backup access.
- [ ] Review upload/quarantine/scanner promotion, object versioning, exact-version deletion, queue leases and worker identities.
- [ ] Review rate-limit trust boundary, proxy configuration, Redis outage behavior and quotas.
- [ ] Review threat model for exports, logs, audit events, support tooling and tenant switching.
- [ ] Record findings with severity, owner, due date and retest evidence. No unresolved critical/high finding at release.

### Gate C — provider-backed synthetic staging

**Owner:** authorized adult infrastructure operator.  
**Required output:** isolated staging evidence, not production data.

- [ ] Approve provider, region, contracts, data location, subprocessors and budget.
- [ ] Create separate disposable staging resources with synthetic-only identities/data.
- [ ] Store credentials only in the provider/deployment secret manager; CI must not receive production secrets.
- [ ] Configure managed identity, database, Redis, private object storage, scanner, queue and worker identities as applicable.
- [ ] Verify TLS, exact CORS allowlist, private bucket policy, KMS, least privilege and secret rotation.
- [ ] Implement and review production persistence integration before enabling protected business routes.
- [ ] Execute `docs/105-synthetic-staging-acceptance-plan.md` and record actual results in `docs/106-provider-backed-staging-evidence.md`.
- [ ] Verify readiness fails closed during dependency outages and returns ready only when all required dependencies are healthy.
- [ ] Verify tenant denial across API reads/writes, exports, background workers and object access.

### Gate D — privacy, legal and customer terms

**Owner:** qualified Indian privacy/legal counsel plus adult business owner.  
**Required output:** counsel-approved documents matching the actual deployed service.

- [ ] Complete `docs/97-data-protection-and-retention-register.md` with actual data flows, purposes, controller/processor roles, providers, regions and retention.
- [ ] Review the privacy-notice and terms worksheet at `docs/73-privacy-notice-and-terms-approval-worksheet.md`.
- [ ] Determine applicable Indian law/rules and commencement/transition obligations from current authoritative sources.
- [ ] Approve notice, terms, processor agreements, rights/grievance workflow, breach escalation and deletion/legal-hold behavior.
- [ ] Confirm support/grievance contact and public operator identity.
- [ ] Ensure published statements do not overclaim security, residency, deletion, compliance or tax accuracy.

No placeholder legal entity, address, email, retention period or lawful basis may be invented to fill the worksheet.

### Gate E — CA reconciliation validation

**Owner:** independent practicing Chartered Accountant.  
**Required output:** signed, scoped rule and source-schema decision.

- [ ] Review `docs/96-ca-reconciliation-validation-workbook.md` and `docs/107-ca-review-session-agenda.md`.
- [ ] Review exact standard CSV templates and versioned parser behavior.
- [ ] Decide field mapping, matching keys, normalization, duplicates, rounding/precision, credit/debit notes, amendments and period boundaries.
- [ ] Review manual-review categories and customer-facing wording.
- [ ] Set evaluation metrics and acceptance thresholds before examining final results.
- [ ] Record approve/conditional/reject/out-of-scope decisions, limitations and ruleset version.
- [ ] Keep unsupported native exports and tax conclusions out of scope unless separately approved and implemented.

### Gate F — recovery and operations

**Owner:** adult service owner and infrastructure operator; independent reviewer witnesses.  
**Required output:** actual restore report, alert exercise and incident tabletop.

- [ ] Set business-approved RPO/RTO, backup retention and restore cadence.
- [ ] Configure encrypted database and object backups with key recovery and access controls.
- [ ] Restore into a separate isolated destination using synthetic fixtures.
- [ ] Verify database rows, tenant constraints/RLS, audit lineage, object versions/checksums, KMS decryptability and end-to-end workflow.
- [ ] Measure actual recovery point and elapsed restore time; record failures.
- [ ] Configure private redacted log sink, metrics, alerts, retention, access review and adult on-call rota.
- [ ] Exercise synthetic database/Redis/storage/scanner/backup/security alerts and incident response.
- [ ] Verify escalation, credential rotation, containment and service-resume approval.

### Gate G — manual accessibility and release review

**Owner:** independent accessibility reviewer and adult release owner.  
**Required output:** signed device QA report and exact-commit go/no-go decision.

- [ ] Test Android Chrome at narrow phone width, portrait and landscape.
- [ ] Test TalkBack names, roles, focus order, announcements and touch targets.
- [ ] Test keyboard-only use, contrast, 200%/400% zoom and reflow.
- [ ] Test session expiry, revocation, organization switching and slow/offline network in approved staging.
- [ ] Record exact device/OS/browser/assistive technology, tester, date, defects and retest.
- [ ] Freeze exact commit and immutable artifact digest; verify CI, migration plan, rollback, backup and smoke tests.
- [ ] Obtain written security, privacy/legal, CA, accessibility and adult-owner decisions.
- [ ] Only then consider a separately authorized limited pilot. A pilot is not automatic production approval.

## 4. Evidence record template

For every gate, record:
- Gate ID and decision.
- Exact commit SHA and artifact digest.
- Environment and provider region (or local disposable CI).
- Date/time and timezone.
- Operator and independent reviewer.
- Test procedure and synthetic fixture version/checksum.
- Expected and actual outcomes.
- Sanitized evidence reference.
- Findings, remediation owner and retest date.
- Explicit approval or rejection and any scope limitations.

Do not place private reviewer reports, customer information or credentials in this public repository. Store restricted evidence in an access-controlled location selected by the adult owner.

## 5. Current decision

| Workstream | Current status |
|---|---|
| Repository automation on current main | PASS — CI 4/4 |
| Core v0.1 UI/API development | Development prototype; production persistence intentionally disabled |
| Provider-backed staging | NOT EXECUTED |
| Production identity/database/storage/scanner | NOT APPROVED / NOT PROVISIONED |
| Independent security review | NOT EXECUTED |
| Privacy/legal notice and terms | DRAFT WORKSHEETS ONLY |
| CA domain validation | NOT EXECUTED |
| Backup restore and operational alerts | NOT EXECUTED |
| Android/TalkBack/manual accessibility | NOT EXECUTED |
| Production release authorization | NO-GO |

**Release rule:** keep the product in synthetic-data-only development until every applicable gate has independent evidence and the responsible adult business owner signs the exact release decision.

## Superseding handoff snapshot — 14 Dec 2026

**Current repository baseline:** `beda3b0028e03ce3f6dedf8c6326245bf9d9bd70` (PR #118 merged).  
**Exact post-merge CI:** [49169170461](https://github.com/begumsainara05-gif/Finance-helper-/actions/runs/49169170461), 4/4 jobs passed on the exact main commit.

PR #118 adds device-local persistence for three non-sensitive presentation/reminder preference booleans. It does not provide server sync, account settings persistence, notification delivery or any financial-data storage. No production resource was provisioned and no environment variable was changed to activate the development POC.

Use [docs/110-production-architecture-implementation-contract.md](110-production-architecture-implementation-contract.md) as the engineering acceptance contract for the next implementation phase. It sequences provider approval, production migration design, identity-to-membership integration, same-transaction tenant authorization, file lifecycle, recovery and operational controls. The existing POC must not be activated by a configuration-only change.

The current decision remains **NO-GO for production or real financial/taxpayer data**. External reviewers and an accountable adult operator must complete their own gates; the implementation author cannot approve them.

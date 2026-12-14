# Website Trust, Safety and Release Gate

Status: engineering controls and release checklist for the Finance Helper development prototype. This is not a legal opinion, certification, or evidence that every control is deployed.

## Current operating boundary

- Synthetic / fictional data only. Do not upload real GSTINs, invoices, taxpayer records, bank data, credentials, or personal/confidential information.
- The application is a development POC. Authenticated development workspaces may persist records in the connected development database. Demo preview state may be held in browser memory. Users must not assume server-side records, backups, logs, or object versions are automatically deleted.
- Reconciliation is a comparison aid for human review. It does not determine input-tax-credit eligibility, file GST returns, certify compliance, or replace qualified tax advice.
- No real payment, banking, GST filing, government, or production integration is represented as available.
- Customer-facing privacy notice and terms are not approved. Operator identity, support/grievance contact, hosting region, subprocessors, retention schedule, and verified rights-request process remain release blockers.

## Implemented engineering safeguards (verify continuously)

- Protected API operations use verified identity, active organization membership, role/permission checks and tenant-scoped database transactions.
- SQL access is tenant-scoped and backed by PostgreSQL row-level security and integration assertions.
- CSV request bodies are bounded; empty and oversized files are rejected; imports use idempotency keys and strict parsing.
- Reconciliation uses deterministic rules and decimal arithmetic; source lineage is retained in persisted POC results.
- Exception review actions are role-gated and audited in the development workflow.
- Secret scanning, backend tests, TypeScript/frontend build, dependency audit and PostgreSQL integration are required CI checks.
- Application screens disclose demo/development status and the synthetic-data-only restriction. Settings now contains a persistent data-use, storage and product-limit disclosure.

These controls do not prove that a deployed production service is secure. Re-verify against the actual deployment, configuration, provider roles, and runtime.

## Required website rules

### Privacy and data protection
- Publish no privacy notice until the legal operator/controller identity, actual data inventory, purposes, lawful basis/notice/consent flow, recipients, hosting regions, retention, rights process and grievance contact are verified by the responsible owner and qualified Indian counsel.
- Collect only fields necessary for a documented purpose. Do not put taxpayer content, tokens, secrets, or personal data in URLs, analytics, browser telemetry, crash reports, or ordinary application logs.
- Define and test access, correction, export, deletion and grievance handling. Include derived records, source objects, object versions, audit records, replicas and backup expiry; document any lawful retention exception or hold.
- Document each processor/subprocessor, data categories, purpose, region, contract, access model, deletion behavior and incident obligations before enabling it.
- Obtain authorization from the customer before processing third-party invoice/personnel data. Provide clear customer instructions and do not encourage uploading data the customer is not entitled to share.
- No dark patterns: consent must be specific, informed, freely given where required, unbundled, and as easy to withdraw as to give. Do not preselect optional consent.

### Security and account access
- Keep default-deny authorization, tenant isolation and server-side role checks. Never trust a client-supplied organization or user identity without server verification.
- Enforce secure transport, secure session/token handling, short and revocable sessions, MFA where appropriate, rate limits, CSRF protection where cookie-based sessions apply, strict CORS, safe headers and content-security policy compatible with the real build.
- Validate all inputs server-side; encode untrusted output; protect CSV exports from spreadsheet formula injection; bound file size, rows, processing time and memory.
- Keep secrets out of source control and client bundles. Use managed secrets and least-privilege service identities in a separately approved production environment.
- Keep audit records append-only or tamper-evident; restrict access and exclude sensitive payloads. Monitor suspicious access and provide a tested incident response process.
- Perform independent security testing, dependency review, backup restore exercises and tenant-isolation tests before production.

### Transparency and consumer fairness
- Clearly distinguish demo/sample data, persisted development data, and any future customer data.
- Disclose material limitations, pricing, renewal, cancellation, refunds, support and service availability before any paid plan is offered. Do not enable payment collection until terms and fulfillment are approved.
- Never claim "100% secure", "fully compliant", "government approved", "CA certified", guaranteed tax accuracy, automatic filing, or immediate deletion unless the exact claim is independently substantiated.
- Show errors in plain language without exposing stack traces, database details, tokens, or other users' data. Preserve user work where safe and explain retry/recovery behavior.
- Provide a visible way to contact the verified operator/support channel once the owner supplies and validates it. Do not invent contact details.

### Accessibility and inclusive UX
- Target WCAG 2.2 AA and verify with automated checks plus keyboard and screen-reader testing.
- All actions must work by keyboard, have visible focus, meaningful accessible names, logical focus order and no keyboard traps.
- Use semantic headings, landmarks, labels, table headers, status announcements and descriptive errors. Do not communicate status by color alone.
- Maintain text and control contrast, support zoom/reflow at narrow mobile widths, avoid horizontal page overflow, and respect reduced-motion preferences.
- Test common Android screen sizes, desktop browsers, 200% zoom, keyboard-only operation and at least one screen reader. Automated checks do not replace manual testing.

## Release acceptance matrix

| Area | Evidence required | Current state |
|---|---|---|
| Tenant isolation | CI PostgreSQL RLS/identity tests plus independent review on production topology | POC tests exist; production review pending |
| Import/reconciliation integrity | Atomic rollback, idempotency, bounded input, concurrency and lineage tests | CI coverage exists; larger load/operational tests pending |
| Privacy notice and terms | Final text matching actual data flows, signed by owner and qualified counsel | Not approved; do not publish as final |
| Operator and grievance details | Verified legal operator and monitored contact channel | Not supplied/verified |
| Retention and deletion | Approved schedule and end-to-end deletion/backup-expiry evidence | Not implemented/verified end-to-end |
| Vendor/subprocessor controls | Complete inventory, regions, contracts and security review | Pending |
| Production infrastructure | Isolated production environment, managed secrets, TLS, database, storage, backups, monitoring and recovery drill | Not provisioned |
| Accessibility | WCAG 2.2 AA audit plus manual Android/keyboard/screen-reader QA | Automated checks only; manual QA pending |
| Incident response | Named accountable adult/business owner, escalation contacts, tabletop exercise and tested recovery | Pending |
| Tax/domain accuracy | CA-reviewed rules, edge cases, change control and sign-off | Pending |

## Mandatory launch blockers

Do not accept real taxpayer/client data, enable paid plans, connect production identity/providers, or deploy as a production financial service until all applicable rows above have evidence and approvals. Required approvals include:
1. Accountable adult/business owner for the service and its budget.
2. Qualified Indian legal/privacy counsel for current applicable law, notices, contracts, retention, rights and grievance obligations.
3. Qualified CA/tax-domain reviewer for reconciliation semantics and user-facing claims.
4. Independent security reviewer for architecture, deployment, access controls and incident readiness.
5. Product/release owner confirming the shipped UI and published notices match the actual service.

## Change control

For each release, record the commit SHA, CI run and all job results, dependency audit, security/privacy changes, unresolved risks, reviewer identity/role, approval date and rollback plan. Re-run the relevant tests whenever authentication, data flows, storage, export, logs, vendors, or retention behavior changes.

# Synthetic Staging Acceptance Plan

**Status: PLAN ONLY — NOT EXECUTED.** This plan is for a separately approved staging environment using fabricated data. It must not be run against production or a live customer dataset.

## Entry criteria

- Staging environment is isolated from production accounts, databases, buckets, queues, identity clients and keys.
- All records are fabricated and carry an obvious synthetic marker.
- No production credentials or production data are available to CI or staging test workers.
- A named authorized adult operator owns the environment and can stop the test.
- Test commit, environment configuration and cleanup procedure are recorded.
- Any provider API costs are approved in advance by the responsible adult owner.

## Test identity and tenant fixtures

Create two synthetic organizations (ORG-A and ORG-B), one user with membership in each, one user with access only to ORG-A, and one revoked user. Use clearly synthetic labels and reserved example domains/identifiers. Never use real GSTINs, client names, email addresses or invoice data.

## API and tenant isolation

- [ ] ORG-A user can read only ORG-A fixtures.
- [ ] ORG-A user cannot read ORG-B records by guessed ID, list filters, search, export, pagination or modified request body.
- [ ] User with no membership receives denial for organization-scoped routes.
- [ ] Revoked membership is denied on the next authorized request according to the documented revocation model.
- [ ] Role downgrade removes privileged actions without relying on frontend hiding.
- [ ] Background jobs preserve organization/client scope and cannot infer tenant from untrusted payload alone.
- [ ] Signed download/export URLs cannot access another tenant's objects and expire/revoke as designed.
- [ ] Audit events identify the actor and organization without storing tokens or unnecessary personal data.

Record request/response status, correlation ID and sanitized evidence. Do not include authorization headers or full source payloads.

## File quarantine and scanner workflow

Use benign synthetic CSV fixtures and a controlled test-only scanner adapter.
- [ ] Upload limits enforced before parsing.
- [ ] Filename is treated as display metadata only; storage key is server-generated.
- [ ] Content type and file signature are checked independently.
- [ ] Quarantined object is private and cannot be fetched through public URLs.
- [ ] Parser cannot read an object before scanner approval.
- [ ] Scanner timeout/unavailable/stale-signature states fail closed.
- [ ] Repeated scan/import delivery is idempotent.
- [ ] Exact object version and scan result are linked to import/audit lineage.
- [ ] Failed or abandoned upload cleanup is lease-fenced and does not delete a newer version.
- [ ] Deletion journal verifies exact object-version deletion; normalized rows, exports, logs and backups follow their own approved lifecycle.

Do not upload real malware or create a malicious sample for this exercise. Use benign test files and controlled adapter responses.

## Database and Redis outage exercise

Run only in isolated staging with operator approval.
- [ ] Stop or deny staging database connectivity; liveness remains process-only while readiness returns 503.
- [ ] Restore database connectivity; readiness returns 200 only after a successful read-only query and all other dependencies pass.
- [ ] Stop Redis; readiness returns 503 and rate limiting/token revocation fail closed according to their documented behavior.
- [ ] Restore Redis; confirm no stale authorization state or rate-limit bypass.
- [ ] Verify readiness response contains booleans only and no provider diagnostics.
- [ ] Verify no sensitive values appear in structured logs or alert payloads.

## Import/reconciliation acceptance

- [ ] Standard Finance Helper CSV template is accepted with valid synthetic rows.
- [ ] Unsupported native GST/ERP exports are rejected with clear safe messaging; never label them supported without CA-approved mapping.
- [ ] Invalid required fields are rejected or marked needs-review; no silent coercion.
- [ ] Duplicate source rows remain visible and are not auto-selected.
- [ ] Same key with different date/value/tax components becomes a reviewable difference under current rule behavior.
- [ ] Exact matches preserve source-row lineage, rule version and deterministic result.
- [ ] Re-running the same files under the same ruleset produces equivalent classifications.
- [ ] Exports include rule version and explain comparisons without claiming ITC eligibility or government verification.

## Recovery exercise

Use a disposable destination and a synthetic backup only.
- [ ] Restore schema and rows to isolated destination.
- [ ] Verify row counts, foreign keys, tenant scope and RLS/role attributes.
- [ ] Verify file object versions, checksums and encryption key access.
- [ ] Re-run synthetic import/reconciliation/export workflow.
- [ ] Verify audit chain/append-only constraints and revoked-membership denial.
- [ ] Measure recovery point and elapsed restore time against targets approved by business owner.
- [ ] Destroy test destination and temporary identities; record cleanup.

## Results and release decision

- Test run ID:
- Commit SHA:
- Environment/provider/region:
- Fixture version/checksum:
- Operator:
- Start/end time:
- Passed/failed/blocked cases:
- Defects and remediation:
- Sanitized evidence URL:
- Cleanup verification:
- Independent reviewer:
- Decision: PASS / CONDITIONAL / FAIL

A staging pass is not production authorization. Production still requires separate provider, legal, CA, privacy, backup, monitoring, accessibility and release approvals.

# Backup, Restore and Incident Response Runbook

- Status: **PROCEDURE DRAFT — NO PRODUCTION RESTORE EVIDENCE**
- Environment: synthetic-only development until an operator approves a production design
- Objective: make recovery and incident handling testable before customer onboarding

This runbook does not assert that backups exist. A provider's advertised backup feature is not proof that Finance Helper can restore a consistent, usable tenant dataset.

## 1. Recovery objectives

The business owner must approve these values before production:

| Metric | Approved target | How to measure |
|---|---|---|
| Recovery Point Objective (RPO) | NOT SET | Maximum acceptable data loss, measured from last recoverable consistent point |
| Recovery Time Objective (RTO) | NOT SET | Time from incident declaration to verified service restoration |
| Maximum tolerated outage | NOT SET | Business-approved service interruption |
| Backup retention | NOT SET | Counsel/operator-approved retention schedule |
| Restore test frequency | NOT SET | Risk-based schedule approved by operator |

Do not select arbitrary targets or imply that a free-tier provider configuration meets them.

## 2. Backup scope

Inventory and confirm whether each item is backed up, how often, where, under which key and who can restore it:

- PostgreSQL schema, tenant data, identity mappings and audit history.
- Private object storage including exact object versions and required metadata.
- Application configuration and migration history (never secrets in source-control backups).
- Encryption/KMS key recovery and key-owner access.
- Operational metadata for queues, leases and scheduled jobs.
- Privacy/retention/legal-hold state.
- Monitoring and incident evidence required for reconstruction.

A database-only restore is incomplete if referenced source object versions, KMS keys or audit evidence cannot be recovered.

## 3. Isolated restore drill

Use a disposable destination project/account and fabricated fixtures only.

1. Approve the drill window and identify the exact backup/snapshot/version.
2. Create an isolated destination with no public ingress and no customer credentials.
3. Restore database and object metadata/data according to the provider's documented process.
4. Apply the matching application migration version; never run forward migrations blindly against a restored production database.
5. Verify schema version, row counts, foreign keys, tenant constraints, RLS flags/policies and role attributes.
6. Verify exact object versions, checksums, KMS decryptability and private access behavior.
7. Run synthetic end-to-end workflow: authenticate fixture identity, resolve membership, create client, import two synthetic files, reconcile, create exception, read audit trail and export workpaper.
8. Test cross-tenant denial and revoked-membership denial after restore.
9. Verify no public bucket/object access and no secrets or real data in test output.
10. Record elapsed restore time, recovery point timestamp, missing records/objects and all failed checks.
11. Destroy the isolated destination and temporary credentials using the approved process.
12. Obtain operator sign-off and update measured RPO/RTO.

Acceptance requires all integrity/security checks to pass and measured RPO/RTO to meet the approved targets. A restore that returns HTTP 200 but loses audit lineage or file objects is a failure.

## 4. Incident response

### Severity guide

- SEV-1: suspected cross-tenant exposure, credential compromise, unauthorized data access, malware reaching trusted processing, or material integrity loss.
- SEV-2: major service outage, failed backup/restore, broad import corruption or prolonged loss of a critical control.
- SEV-3: contained single-workspace failure with no evidence of unauthorized access or material integrity impact.
- SEV-4: low-impact defect or support issue.

The incident commander must be an appointed adult operator with authority to suspend processing and contact providers/reviewers.

### First response

1. Protect people and data; stop affected uploads, workers, exports or access paths where needed.
2. Preserve relevant security evidence without copying unnecessary taxpayer data.
3. Revoke compromised sessions and credentials through approved provider controls; rotate secrets via secret manager.
4. Restrict affected service identities and storage/database access.
5. Establish scope, affected tenants/data classes, time window and whether data was accessed, altered, lost or disclosed.
6. Notify legal/privacy counsel and the responsible business owner immediately.
7. Follow the legally approved notification and customer communication procedure; do not improvise statutory deadlines.
8. Recover from a verified clean point and re-run integrity/tenant-isolation checks.
9. Document timeline, root cause, impact, corrective actions and required follow-up.
10. Reopen processing only after explicit incident commander and security-owner approval.

### Evidence handling

- Do not put access tokens, passwords, DSNs, full GST exports or unnecessary identifiers in issue comments.
- Store evidence in an access-controlled incident system with integrity metadata.
- Keep an immutable incident timeline and record who accessed evidence.
- Avoid public discussion of exploitable details before remediation.

## 5. Tabletop and restore evidence record

- Drill/incident ID:
- Date and environment:
- Backup identifier and recovery point:
- Destination isolation verified by:
- Schema/migration version:
- Database integrity result:
- Object-version/checksum result:
- RLS/role/tenant isolation result:
- Authentication/revocation result:
- Synthetic import/reconciliation/export result:
- Measured RPO:
- Measured RTO:
- Failed checks and remediation:
- Cleanup evidence:
- Operator approval:
- Security reviewer approval:
- Next drill date:

## 6. Current release status

No production backup service, retention schedule, approved RPO/RTO or isolated restore evidence is recorded by this runbook. The existing CI database tests validate synthetic transaction behavior; they are not backup/restore tests. Production remains NO-GO until the drill is completed and signed off.

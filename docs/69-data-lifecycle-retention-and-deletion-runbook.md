# Data Lifecycle, Retention and Deletion Runbook

Status: **database deletion-outbox and legal-hold controls implemented in the synthetic POC; provider deletion and full data erasure remain unimplemented; not legal advice**.
Data mode: synthetic fixtures only until the release owner, privacy reviewer and qualified counsel approve the deployed design.

## 1. Non-negotiable rules

- Do not accept real GST, invoice, taxpayer, banking or customer records in this POC.
- Do not retain uploaded original files in public buckets, application logs, analytics, crash reports or support exports.
- Do not invent retention periods. A named owner must approve a retention schedule for each data class after legal and contractual review.
- A deletion request is not complete merely because a UI row disappears. It must cover primary records, derived records, object versions, queues, caches, exports, logs where legally deletable, and backup expiry.
- If a required storage provider cannot prove private access, deletion, version handling and audit evidence, disable upload/retention rather than accepting files.

## 2. Data inventory and lifecycle matrix

| Data class | Current POC status | Required lifecycle control before production | Evidence required |
|---|---|---|---|
| OIDC issuer/subject | Verified identity foundation | Minimize claims; map to internal ID; define unlink/account closure process | Provider config, mapping tests, account workflow |
| User and organization membership | Synthetic PostgreSQL POC | Active/suspended/revoked states; access revocation; correction and closure | Membership audit trail and revocation tests |
| GSTIN, legal names, invoice/tax rows | Synthetic-only | Purpose limitation, encryption, tenant isolation, approved retention and deletion | Data-flow map, access tests, deletion report |
| Original uploaded file bytes | Not retained by current parser path | If later retained: private quarantine, immutable object version, malware scan, authorized access, expiry | Bucket policy, scan evidence, restore/delete test |
| Normalized import rows | Synthetic PostgreSQL POC | Link to source job; delete or legally hold consistently with source data | Referential deletion tests and audit record |
| Reconciliation results | Synthetic PostgreSQL POC | Define dependency on source rows and retention window | Cascade/retention test, export inventory |
| Audit/security events | POC event records | Minimize payload; separate security retention from business data; restrict read access | Schema review, access logs, approved schedule |
| Backups and snapshots | No production provider selected | Document backup expiry, restore access, deletion limitations and legal hold behavior | Provider configuration and restore drill |
| Telemetry and support records | Deployment-dependent | No taxpayer values, tokens, secrets or unnecessary identifiers | Redaction tests, sample logs, support procedure |

## 3. Required retention schedule (must be completed by owners)

Do not use a guessed global default. Record the following for every data class before production:

- Data class and purpose.
- Legal/contractual basis and applicable jurisdiction.
- Retention duration and event that starts the clock.
- Whether a statutory or contractual hold may suspend deletion.
- Primary-store deletion method and expected completion time.
- Backup expiry behavior and maximum residual period.
- Owner accountable for exceptions.
- Audit evidence and review cadence.

A blank schedule is a release blocker. "Keep indefinitely" is not an acceptable default without a documented legal basis and approval.

## 4. Deletion workflow

1. Authenticate the requester and verify their authority for the relevant account/organization.
2. Record a minimal request ID, scope, received time and status. Do not copy invoice content into the request record.
3. Check legal hold and contractual retention requirements with the designated reviewer. Do not silently reject or bypass a hold.
4. Enumerate primary and derived records by stable internal IDs and organization ID.
5. Enumerate object versions, exports, queued jobs, caches and provider-side replicas.
6. Execute deletion through tenant-scoped, least-privilege operations. Make the operation idempotent and safe to retry.
7. Prevent queued/background jobs from recreating deleted data; cancel or fence jobs using the request generation/version.
8. Record completion counts and failures without recording deleted content.
9. Expire backups according to the approved backup schedule; explain any residual backup window accurately to the requester.
10. Have a second authorized reviewer verify the deletion evidence for high-sensitivity records.

## 5. Required automated tests

- Cross-tenant deletion attempt is denied.
- Requester cannot delete another user's organization without the required role and verified authority.
- Repeated deletion is idempotent.
- Partial provider failure is visible and retryable; the request is not falsely marked complete.
- Background workers cannot recreate records after a deletion tombstone/fence.
- Object versioning and backup expiry are included in test evidence.
- Legal hold prevents deletion only for the approved scope and is auditable.
- Deleted values do not reappear in search, export, report, cache or audit payloads.

## 6. Release sign-off

| Role | Required sign-off |
|---|---|
| Product/data owner | Purposes, data minimization and completed retention schedule |
| Qualified privacy counsel | Applicable law, notices, rights handling, retention and hold analysis |
| Security reviewer | Access controls, deletion implementation, backup behavior and evidence |
| Operations owner | Provider configuration, monitoring, restore and deletion runbook |
| Release owner | Confirms all required sign-offs and unresolved exceptions |

Until all applicable fields and sign-offs are complete, keep synthetic-only mode and do not onboard customers.


## 7. Implemented synthetic database controls (migration 020)

The POC now includes a source-file retention outbox with:
- Expiry-based enqueueing and one job per source file.
- Separate retention-worker execution rights and bounded `SKIP LOCKED` leases.
- Lease-token fencing, retry timestamps and bounded failure codes.
- Legal-hold records controlled through a separate compliance-only role.
- Hold-aware queueing and completion checks.
- Completion only after the worker supplies the exact immutable object version, confirmation that all object versions were removed, a positive version count and a SHA-256 digest of the provider receipt.
- A source-file `deleted` tombstone after provider-confirmed object deletion.

This does **not** delete original object bytes by itself. It is an outbox/state machine awaiting an approved storage adapter. It also does not erase normalized rows, reconciliation results, audit records, exports, logs, caches or backups. Those data classes need a separately approved retention schedule and complete deletion implementation.

The database tests prove the state machine using synthetic fixtures only. They do not prove a real provider's deletion semantics or legal-hold validity. See [Atomic File Lifecycle and Retention](76-atomic-file-lifecycle-and-retention.md).


## 8. Durable quarantine-orphan deletion evidence (migration 026)

The synthetic POC now records every aged quarantine inventory candidate in `quarantine_orphan_deletion_journal` before any provider deletion. The journal is inaccessible directly to the orphan worker; the worker uses narrow SECURITY DEFINER functions to record candidates, claim work, persist success receipts and record retryable failures.

Controls include:
- Exact immutable object-key/version uniqueness and a minimum 24-hour first-seen observation grace.
- Registration checks during inventory and again at claim/completion to reduce inventory-to-delete races.
- Bounded batches, `SKIP LOCKED` claims, five-attempt dead-lettering and lease-token fencing.
- Expired-lease recovery and sanitized failure codes.
- Exact-version provider receipt digest persisted before a journal entry is marked deleted.
- A dedicated NOLOGIN lifecycle-owner function boundary; the orphan worker receives no direct journal-table access.

This journal covers orphaned quarantine object versions only. It does not implement full customer-data erasure, backup expiry, normalized-row deletion, exports/log/cache deletion or a legal retention schedule. Provider calls remain external and no worker is deployed. The migration and PostgreSQL assertions run in CI using synthetic data only.

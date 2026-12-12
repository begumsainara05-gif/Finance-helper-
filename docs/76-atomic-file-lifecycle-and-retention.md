# Atomic File Lifecycle and Retention Integration (Synthetic POC)

Status: **database lifecycle routines and PostgreSQL assertions implemented; no external storage/scanner adapter enabled**.
Scope: synthetic test fixtures only. This is not a production migration.

## Scan-result transition

Migration `database/poc/020_atomic_file_lifecycle_and_retention.sql` adds a dedicated non-login lifecycle owner and a separate non-login scanner worker role. The scanner worker receives only EXECUTE on `record_source_file_scan_result`; it receives no direct table read/write grants.

The SECURITY DEFINER routine, owned by the non-login lifecycle role, locks the tenant-owned source-file row, rechecks quarantine state and exact immutable object version/SHA-256, validates scanner identity, signature freshness and scan timestamps, appends a scan attempt, and updates the state in the same transaction. `clean` promotes to clean; `rejected` marks rejected; `error` remains pending_scan. The original quarantine trigger now allows state changes only when the database current role is the dedicated function owner. New file inserts must still start quarantined.

The ledger stores signature-database update time. Evidence remains append-only and inaccessible to the API role. The Python evidence validator remains an additional pure policy guard, not the source of authorization.

## Retention and deletion outbox

The migration adds:
- A legal-hold ledger with one active hold per source file.
- A tenant-linked deletion outbox with bounded claim leases, retry timing, attempts, provider receipt digest, deleted immutable version and count of removed versions.
- A retention enqueue routine for expired source files.
- A `SKIP LOCKED` claim routine to support concurrent retention workers.
- A completion routine that requires a current lease, exact object version, confirmation that all versions were deleted, at least one deleted version and a receipt SHA-256 before tombstoning the source-file state.
- A failure routine with bounded retry delays.
- Separate compliance-only hold placement/release routines. Holds block queue claims and completion; release re-queues blocked work.

The database does not delete object bytes. A real storage adapter must execute the provider's version-aware deletion, verify the response, hash a minimal receipt and then call the completion routine. The routine does not accept a generic "success" flag as sufficient evidence.

## Deliberate boundaries

- This migration does not provision cloud storage, queues, malware scanning, worker compute, KMS, secrets, DNS or TLS.
- Scanner and retention database roles are NOLOGIN. A reviewed deployment must provision workload identities and grant only the corresponding role; do not share API credentials with workers.
- A clean verdict is evidence about a specific object version, not permission for the parser to read it. A separate clean-object read path and parser isolation are still required.
- Deletion marks the source-file metadata as deleted after the provider receipt. It does not cascade-delete normalized import rows, reconciliation outputs, audit history, backups or unrelated records. Those require a separately approved data-class retention schedule and deletion workflow.
- A legal hold is represented by a hashed opaque reference; this does not determine whether a hold is legally valid. Qualified counsel/compliance owners must control the role and approve each hold.
- The retention queue is a database outbox, not a provider queue or scheduler. A supervised worker and alerting are still required.
- No customer, GST, taxpayer or banking data may be used.

## CI evidence

The PostgreSQL 16 CI pipeline applies migration 020 after migrations 001–019 and runs assertions for:
- Atomic exact-object scan evidence and clean-state transition.
- Rejection of digest mismatch and direct scanner-worker state updates.
- Expired-file enqueue, lease claims, receipt verification and deletion tombstone.
- Legal hold blocking, release/requeue, retry state and stale-lease fencing.
- API-role denial from privileged scan and retention entry points.

Passing these assertions is a synthetic POC regression signal, not independent security review or production approval.

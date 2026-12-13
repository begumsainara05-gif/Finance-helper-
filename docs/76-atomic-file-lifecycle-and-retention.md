# Atomic File Lifecycle and Retention Integration (Synthetic POC)

Status: **database lifecycle routines, leased scanner outbox and PostgreSQL assertions implemented; no external storage/scanner adapter enabled**.
Scope: synthetic test fixtures only. This is not a production migration.

## Scan-result transition

Migration `database/poc/020_atomic_file_lifecycle_and_retention.sql` adds a dedicated non-login lifecycle owner and a separate non-login scanner worker role. The scanner worker receives only EXECUTE on `record_source_file_scan_result`; it receives no direct table read/write grants.

The SECURITY DEFINER routine, owned by the non-login lifecycle role, locks the tenant-owned source-file row, rechecks quarantine state and exact immutable object version/SHA-256, validates scanner identity, signature freshness and scan timestamps, appends a scan attempt, and updates the state in the same transaction. `clean` promotes to clean; `rejected` marks rejected; `error` remains pending_scan. The original quarantine trigger now allows state changes only when the database current role is the dedicated function owner. New file inserts must still start quarantined.

The ledger stores signature-database update time. Evidence remains append-only and inaccessible to the API role. The Python evidence validator remains an additional pure policy guard, not the source of authorization.

## Scanner work queue and lease-fenced result path

Migration `database/poc/021_leased_scanner_work_queue.sql` adds a tenant-linked scan outbox and a separate NOLOGIN intake-worker role. The intake role can enqueue quarantined files only when an immutable object version exists. Enqueueing atomically changes the file to `pending_scan` under the lifecycle owner.

The scanner worker claims jobs with `SKIP LOCKED` and a bounded lease. Its claim response contains only the exact opaque storage key, immutable object version, expected SHA-256, byte size and detected content type needed to retrieve and inspect the object. The worker cannot query or mutate source-file or scan-job tables directly. Result submission requires the active job ID and lease token; stale, expired or mismatched leases are rejected. A successful result writes evidence, changes the file state and completes the job atomically. Scanner errors remain pending and are scheduled for retry; after five claimed attempts the job enters terminal `dead_letter`; rejected files remain non-processable.

This is a database queue/contract, not a deployed queue or scanner. The worker still needs a real, approved private-storage adapter, scanner engine, workload identity and runtime.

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
- A clean verdict is evidence about a specific object version, not blanket permission to read it. Migration 025 adds a separate parser-role lease and exact-version read path for clean files; that worker remains undeployed and requires independent review and workload-identity controls.
- Deletion marks the source-file metadata as deleted after the provider receipt. It does not cascade-delete normalized import rows, reconciliation outputs, audit history, backups or unrelated records. Those require a separately approved data-class retention schedule and deletion workflow.
- A legal hold is represented by a hashed opaque reference; this does not determine whether a hold is legally valid. Qualified counsel/compliance owners must control the role and approve each hold.
- The retention queue is a database outbox, not a provider queue or scheduler. A supervised worker and alerting are still required.
- No customer, GST, taxpayer or banking data may be used.

## CI evidence

The PostgreSQL 16 CI pipeline applies migrations 020–022 after migrations 001–019 and runs assertions for:
- Atomic exact-object scan evidence and clean-state transition.
- Rejection of digest mismatch and direct scanner-worker state updates.
- Expired-file enqueue, lease claims, receipt verification and deletion tombstone.
- Legal hold blocking, release/requeue, retry state and stale-lease fencing.
- API-role denial from privileged scan and retention entry points.
- Intake-only enqueue, scanner-only claim/result submission, exact object metadata, lease fencing and scanner retry state.

Passing these assertions is a synthetic POC regression signal, not independent security review or production approval.


## Worker adapter status

The optional S3, ClamAV and one-job orchestration code is in `backend/app/storage/` and `backend/app/workers/file_scan_worker.py`. The worker commits a lease before network calls, verifies exact object version and digest, and persists the result through the lease-fenced database function. Migration 022 moves jobs to terminal `dead_letter` after five claimed attempts. These components are covered by synthetic unit tests; no cloud or daemon is live.


## Durable orphan deletion journal (migration 026)

Migration `026_durable_orphan_deletion_journal.sql` adds a separate RLS-protected journal for aged, unregistered quarantine object versions. Candidate identity is unique by exact object key and immutable version. The worker records candidates before deletion, and the database requires a 24-hour first-seen grace period before claims. Exact registration is checked again when claiming and completing work.

Only SECURITY DEFINER functions owned by the NOLOGIN lifecycle-owner role can access the journal. The orphan worker can record, claim, complete and fail jobs through narrow function grants, but has no direct table privileges. Claims use bounded `SKIP LOCKED` selection and lease tokens; retries are capped at five; expired leases are recoverable; completion stores a SHA-256 digest of the exact-version provider receipt.

The provider adapter remains external. A database journal entry marked deleted means a worker supplied a matching provider receipt digest; it is not an independent verification of provider durability, and this POC has no deployed provider worker or monitoring.

CI applies migration 026 and runs its PostgreSQL assertions with synthetic fixtures. This is not production approval or a complete data-erasure system.

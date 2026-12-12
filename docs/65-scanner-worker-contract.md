# Scanner Worker Contract and Integration Blueprint

- Status: **leased PostgreSQL scanner outbox and result fencing implemented in the synthetic POC; external scanner/storage worker is not deployed**
- Scope: future malware/content scanning for quarantined source files.
- Data policy: synthetic fixtures only until every release gate is approved.
- Prerequisite: `docs/64-secure-file-ingestion-design.md`.

## 1. Non-negotiable trust boundary

The browser, upload request, filename, extension, declared MIME type, client digest, parser result, queue payload and ordinary application role are untrusted. None can assert that a file is clean.

A clean result is admissible only when all of these are true:

1. The storage provider returns the exact immutable object version recorded at intake.
2. The scanner reads that exact version, not a mutable key's latest version.
3. The scanner computes or independently verifies SHA-256 over the bytes it actually inspected.
4. The scanner reports successful completion and a positive clean verdict.
5. The scanned version and digest exactly match the intake metadata.
6. The scanner identity, engine version, signature-database version and timestamps are recorded.
7. The trusted persistence path verifies the evidence and performs an authorized state transition atomically.
8. The file remains non-processable if any condition is missing, stale, ambiguous or unavailable.

A successful HTTP response, accepted upload, successful CSV parse, absent detection, timeout, scanner crash or fabricated test result is not a clean verdict.

## 2. Provider-neutral port contracts

The implementation should define narrow interfaces rather than bind business logic to one cloud SDK.

### Immutable object identity

The object reference passed between intake, queue and scanner must include:

- provider identifier and approved region;
- private bucket/container identifier;
- opaque server-generated object key;
- immutable version/generation identifier;
- server-computed SHA-256;
- byte size and source-file UUID.

The key is not sufficient identity on its own. Every read must request the exact version/generation. If the provider cannot guarantee immutable version reads and private access, it is not an acceptable adapter.

### Scanner result

A scanner result must include:

- exact object version requested and exact version scanned;
- expected and scanned SHA-256 values;
- scanner product, engine version and signature database version/timestamp;
- explicit verdict: clean, rejected or error;
- bounded machine-readable failure code for non-clean results;
- start/end timestamps and correlation ID.

The adapter must reject malformed or incomplete scanner responses. Do not convert unknown verdict strings to clean. Do not infer a clean verdict from a zero exit code alone unless the selected scanner's documented protocol defines that as a complete positive verdict and the adapter validates the response schema.

### Storage and scanner interfaces

- Storage adapter: write private quarantine object, read exact version, inspect metadata, delete exact version, and reconcile orphaned objects.
- Scanner adapter: submit/read exact bytes or exact version reference, await a bounded result, and return a validated result.
- Queue adapter: publish idempotent scan work, lease with bounded visibility, acknowledge only after durable result handling, and support dead-letter/alert policy.
- Evidence repository: append attempt evidence; never expose a general update/delete operation.
- State-transition service: one narrowly scoped operation that verifies evidence and changes processability atomically. No client-facing endpoint may invoke it with client-controlled verdict data.

No local fake adapter may be wired into staging or production or be capable of returning an accepted clean result.

## 3. Worker processing algorithm

1. Receive a queue message containing only opaque source-file ID and correlation ID. Do not trust object key, tenant ID, digest or verdict copied into the message.
2. Load authoritative metadata through a narrowly scoped tenant-safe worker identity.
3. Confirm file is still eligible and quarantined/pending under the approved state machine.
4. Acquire a bounded lease/claim to prevent duplicate concurrent processing.
5. Resolve the exact private object version from authoritative metadata.
6. Stream that exact version through a byte limit while calculating SHA-256. Never load unbounded content into memory.
7. Submit the exact bytes/version to the configured scanner using the approved isolated adapter.
8. Validate the complete scanner response and compare object version, digest, scanner identity, signature freshness and timing against policy.
9. Append immutable attempt evidence. Retries create a new attempt number; historical evidence is never overwritten.
10. If and only if all clean conditions pass, call the trusted state-transition operation. It must re-check current state and exact metadata/evidence inside the same transaction.
11. Acknowledge the queue message only after the durable outcome is committed.
12. Emit sanitized metrics and audit events; never log file bytes, taxpayer values, credentials, signed URLs or raw provider/scanner response bodies.

A duplicate message must be safe. A stale worker must not overwrite a newer attempt or transition a file after its lease expires. Use compare-and-set/row-lock semantics and attempt identity to prevent races.

## 4. Failure matrix

| Condition | Required outcome |
|---|---|
| Missing provider/scanner configuration | Remain non-processable; alert |
| Private storage write/read failure | No clean state; bounded retry or terminal operational failure |
| Object version missing or changed | Reject/hold; never scan latest version as substitute |
| Digest mismatch before/after scanning | Reject/hold; security alert |
| Scanner malware verdict | Rejected; no parser invocation |
| Unsupported content or malformed response | Rejected/error; no parser invocation |
| Scanner timeout, crash or unavailable service | Remain quarantined/pending; bounded retry |
| Stale signature database | Do not accept clean; follow approved freshness policy |
| Duplicate queue delivery | One effective transition; immutable separate attempt only when a real retry occurred |
| Lease expiry / concurrent worker | Stale worker cannot commit |
| Database outage after scan | No acknowledgement until evidence/outcome durable; retry idempotently |
| Storage deletion failure | Do not mark deleted; retain alert and retry record |
| Unknown state or unknown verdict | Fail closed and alert |

Operational retry exhaustion must never silently convert a file to clean or deleted. Define retry ceilings and alert ownership before enabling the worker.

## 5. Least-privilege identities

Keep identities separate:

- API intake identity: may create quarantine metadata and upload private objects; cannot set scan state or write scanner evidence.
- Scanner worker identity: may claim eligible work, read only the exact quarantined object versions it needs, and submit validated attempt evidence through a narrow repository boundary. It must not have general tenant table access or unrestricted SQL.
- Transition identity: may execute only the reviewed atomic transition operation; it cannot read arbitrary customer records or change unrelated file metadata.
- Parser worker identity: may read only files with a verified clean state and may write normalized import records through a separate constrained boundary.
- Retention worker identity: may delete exact expired object versions and record verified deletion outcomes; it cannot mark an object deleted before provider confirmation.
- Human operator identity: no routine direct bucket or database write access; emergency access must be time-bound, approved, logged and reviewed.

Do not grant a worker broad table UPDATE rights. Do not use a broad SECURITY DEFINER function. Any privileged database function must pin a safe search_path, validate all tenant/file/state/evidence relationships, use row locks, expose only the required operation, revoke PUBLIC execution, and receive independent review.

## 6. State transition invariants

The intended future state graph is:

`quarantined -> pending_scan -> clean | rejected`

`clean | rejected -> deleted`

- New uploads start quarantined.
- Only trusted intake can enqueue a pending scan after durable private-object metadata exists.
- Only a trusted transition operation can mark clean, after verifying the latest successful attempt for the exact immutable version and digest.
- A new object version is a new file identity or explicit new intake event; it cannot inherit an earlier clean verdict.
- Re-scan creates a new immutable attempt. If policy requires revalidation, processing is suspended until the new attempt passes.
- Deleted is terminal; deletion is recorded only after provider confirmation.
- All transitions are tenant-scoped, idempotent, correlated and audited.

Migration 019 is only a schema experiment for attempt evidence. It adds a future object-version field to source-file metadata, verifies each attempt against that authoritative version and digest, and freezes object identity once evidence exists. It intentionally grants no principal access and does not implement this state graph.

## 7. Required acceptance tests

### Exact-byte and exact-version binding
- A clean verdict for a different version is rejected.
- A clean verdict for a different digest is rejected.
- Missing digest, version, scanner identity, signature version or completion timestamp is rejected.
- A stale signature database cannot authorize clean.
- The scanner cannot substitute a mutable latest-version read.

### Authorization
- API identity cannot read/write evidence or promote state.
- Scanner identity cannot read another tenant's object or update unrelated tables.
- Transition identity cannot change file identity, digest, tenant or client.
- Parser cannot read quarantine, pending or rejected objects.
- Retention cannot mark deletion before object deletion is confirmed.

### Concurrency and recovery
- Duplicate queue delivery produces one effective transition.
- Concurrent workers cannot commit stale attempts.
- Worker crash before evidence commit is safely retried.
- Worker crash after evidence commit but before queue acknowledgement is idempotently recovered.
- Database outage, storage outage, scanner outage and dead-letter exhaustion alert without opening the processing gate.

### Data handling and operations
- No taxpayer data, raw bytes, tokens, signed URLs or scanner payloads appear in logs/traces.
- Quarantine bucket is private at account and bucket policy levels.
- Scanner worker is isolated, resource-bounded and egress-restricted.
- Retention, legal hold, deletion, backup expiry and orphan cleanup are tested end-to-end.
- Restore and incident-response drills are documented.

## 8. Decisions still required

The owner must approve the provider, region/data residency, scanner product, worker runtime, queue, key ownership, signature freshness policy, retention, throughput and cost ceiling before production adapters can be implemented. No paid provider, account, resource or billing should be selected or created without explicit approval.

A qualified security reviewer must approve IAM, worker isolation, state-transition authority and failure behavior. Legal/privacy counsel and a qualified CA must separately review applicable Indian privacy and GST obligations.

## 9. Current decision

**NO-GO for real customer/taxpayer data.** This is a design contract only. The current project has no private object-storage adapter, malware scanner, scanner worker, queue, parser gate, retention worker or production transition authority. Keep the quarantine-only database guard and synthetic fixtures. Do not describe migration 019 as proof of scanning or production readiness.


## 8. Current database implementation boundary (migrations 020–021)

The current synthetic POC now provides:
- An intake-only NOLOGIN role that enqueues eligible quarantined files and atomically moves them to `pending_scan`.
- A scanner-worker NOLOGIN role that claims a bounded lease and receives the exact opaque storage key, immutable version, expected SHA-256, byte size and detected content type through a SECURITY DEFINER routine.
- Lease-token-fenced result submission. The database re-locks the job and source-file row, rechecks version/digest and scanner metadata, appends evidence and transitions file/job state atomically.
- Retry state for scanner errors and rejection of stale leases.
- No direct source-file or scan-ledger table grants to scanner/intake roles.

This implements the database queue and trust boundary, not the external worker. The actual storage adapter must fetch the exact provider version, stream bounded bytes, calculate SHA-256 independently, pass those bytes to an isolated scanner, validate its documented response, and submit the result with the current lease. No provider or scanner has been selected, provisioned or credentialed. The parser/download path remains disabled even after a synthetic clean transition.

PostgreSQL assertions live in `database/poc/021_leased_scanner_work_queue_assertions.sql`; the CI workflow runs them after migration 021. All tests use synthetic fixtures only.


## 9. Adapter code currently available (not deployed)

Two optional adapters now implement the first concrete provider/scanner boundary:

- `backend/app/storage/aws_s3.py`: private S3 bucket validation, random quarantine object writes, immutable version IDs, exact-version reads with independent SHA-256/size checks, and exact-version deletion receipts. Static IAM access keys are rejected; configure workload identity.
- `backend/app/storage/clamav.py`: bounded ClamAV INSTREAM protocol, exact input digest/size check, before/after scanner signature metadata check, strict verdict parsing and sanitized failure outcomes.

The adapters are not enabled by default and are not called by the import API. No bucket, KMS key, IAM role, scanner daemon, network policy, worker deployment or credentials exist yet. The ClamAV signature database date is interpreted as UTC; the deployment must explicitly set the daemon runtime timezone to UTC. An adapter unit test is not proof that a live cloud bucket or malware scanner is configured securely.

CI covers adapter behavior using synthetic fixtures and mocked provider/daemon responses. The next integration layer must be a separately deployed worker that claims the PostgreSQL lease, reads the exact object version, scans it, validates the evidence, and calls the lease-fenced database function before acknowledging the job. The ordinary API process must not receive scanner or bucket credentials.


## 10. Bounded retry behavior

Migration `database/poc/022_bounded_scanner_retries.sql` adds a terminal `dead_letter` status. The lease-fenced failure routine increments no counters itself; it uses the claim routine's authoritative `attempt_count` and transitions to `dead_letter` at five claimed attempts. Dead-letter jobs are excluded from future claims. CI asserts the five-attempt boundary and verifies that a sixth claim cannot retrieve the terminal job. Operational alerting and a human-approved replay process are still deployment requirements.


## 11. Worker orchestration implementation

`backend/app/workers/file_scan_worker.py` is the integration point joining the existing PostgreSQL leased outbox to the optional S3 and ClamAV adapters. It commits the claim before provider calls, reads the exact version, checks the digest, scans, validates clean evidence and persists results with the current lease token. A failed storage/scanner/policy check releases the claim with a fixed failure code. Database failures during result persistence are not swallowed; the lease expires and can be safely reclaimed.

The worker is intentionally a callable one-job library function, not a deployed daemon or API route. It does not create database credentials, grant role membership, poll continuously, acknowledge external queue messages, expose a parser endpoint, or enable real uploads. The API process must not be given scanner or object-store credentials.

Migration 022 enforces a maximum of five claimed attempts before terminal `dead_letter`. Dead-letter replay must be a separately authorized operator action with a recorded reason; no automatic reset is provided.


The process entrypoint is `python -m backend.app.workers.run_file_scanner`. It assumes the dedicated NOLOGIN scanner role and verifies the effective database role has neither superuser nor BYPASSRLS. The worker startup requires successful S3 bucket-security checks and ClamAV VERSION health check. Remote scanner connections require mutual TLS; loopback sidecar connections are permitted without TLS. Deployment requirements are detailed in `docs/77-private-scanner-worker-deployment-runbook.md`.


## 12. Intake API and separate dispatcher

The development-only `POST /api/v1/imports/quarantine` endpoint validates the same tenant/client permission as imports, enforces the 4 MiB body cap and organization-scoped idempotency, writes bytes to private S3 quarantine, records exact version/digest metadata and appends a sanitized audit event. It never parses. When quarantine storage is configured, the old in-process import parser endpoint is disabled.

A separate process `python -m backend.app.workers.run_file_intake_dispatcher` assumes only `finance_helper_intake_worker` and enqueues eligible records. It has no S3 or scanner credentials. The scanner process has a different login principal/role and reads exact versions. This preserves separation between intake dispatch and scanning.

Best-effort deletion compensation does not guarantee cleanup if the request transaction fails at final commit or provider deletion fails. Migration 024 and the orphan reconciler now inventory aged versions and compare exact key/version pairs against PostgreSQL before deletion; they do not yet provide a durable deletion journal. Migration 025 adds a distinct clean-only parser worker that rechecks exact object identity and submits normalized results through lease-fenced database routines. Both workers remain undeployed and require reviewed workload identities, monitoring and operational replay procedures.


## 13. Durable orphan cleanup journal

Migration 026 adds a durable journal for aged unregistered object versions. The orphan reconciler now records each candidate before attempting deletion, claims deletion work through a lease-fenced database function, and stores a digest of the exact-version provider receipt. Registration is checked at inventory, claim and completion boundaries. The database enforces a first-seen grace period, bounded batches, five attempts, dead-lettering and recovery of expired leases. The worker has no direct journal-table privileges.

Provider deletion remains an external operation. A failed or ambiguous provider/database interaction remains retryable or dead-lettered for an authorized operator; it is never silently reported as completed. This code remains undeployed and synthetic-data-only.

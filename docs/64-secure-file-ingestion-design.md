# Secure File Ingestion and Quarantine Design

- Status: **development-only quarantine intake, scanner and clean-file parser code implemented and tested; cloud services and workers not deployed**
- Scope: CSV import intake for the development POC and the future controlled customer environment.
- Data policy: synthetic fixtures only until every release gate is approved.
- Related: `docs/63-production-readiness-gap-audit.md`, `docs/65-scanner-worker-contract.md`, `docs/16-import-and-reconciliation-preview.md`, `database/poc/013_durable_workflow_schema.sql`, `database/poc/016_persistent_import_reconciliation.sql`.

## 1. Current verified state

The current persistent import endpoint is `POST /api/v1/imports`. It requires an authorized tenant context, a client ID, a source type, an idempotency key and `text/csv`. The request body is capped at 4 MiB even when Content-Length is absent or inaccurate. The parser accepts the exact Finance Helper CSV template, limits rows to 5,000, validates UTF-8/CSV structure and stores normalized rows plus import metadata in the synthetic PostgreSQL POC. Original file bytes are not retained. The endpoint is explicitly disabled outside `FINANCE_HELPER_ENV=development`.

Migration 018 initially introduced a quarantine-only guard; migrations 020–023 now provide atomic scan evidence, leased scanner jobs and uploader/idempotency metadata. The development-only `POST /api/v1/imports/quarantine` route writes immutable object metadata through the optional S3 adapter. A separate dispatcher and scanner process use distinct restricted roles, and the ClamAV client validates scanner/signature metadata. The code is covered by synthetic tests, but no cloud bucket, scanner daemon, worker runtime or production credentials have been provisioned. A status column is not proof that a file was scanned.

**No live malware scanner, private object-storage provider, encryption configuration, retention service or production deployment has been selected or verified.** The code currently supports an explicitly selected AWS S3 adapter with strict startup validation and a ClamAV daemon protocol client; neither is enabled by default. Do not mark an upload clean based on a client claim, MIME header, file extension, successful CSV parse, test double or manually edited database row.

## 2. Security objectives

1. Tenant identity and client authorization are established server-side before any upload is accepted.
2. Every new object is private and quarantined; no public bucket, public ACL, static web hosting or unauthenticated object URL is permitted.
3. The API streams with a hard byte limit and does not trust Content-Length, filename, extension or declared MIME type.
4. Object keys are server-generated opaque identifiers. User-supplied filenames are display metadata only and are never paths or storage keys.
5. A file is not parsed into business records, reconciled, downloaded or exported until a trusted scanner has produced a positive clean verdict for the exact immutable object version and SHA-256 digest.
6. Scanner errors, timeouts, unsupported content, missing configuration, stale verdicts and provider outages fail closed.
7. Every state transition is tenant-scoped, authorized, validated and auditable. Clients cannot set scan state or supply scanner evidence.
8. Raw bytes, parsed taxpayer data, signed URLs, credentials and provider error payloads are excluded from application logs and analytics.
9. Retention, deletion, backup expiry and legal holds are explicit and testable.
10. A failure in one tenant's upload or scan must not affect another tenant's data or job state.

## 3. Required processing pipeline

```text
Browser
  -> authenticated API (tenant + client authorization)
  -> bounded streaming intake
  -> private quarantine object (immutable version, checksum)
  -> metadata + idempotency transaction
  -> isolated scanner worker
  -> verified clean verdict for exact object version
  -> isolated CSV parser and schema validation
  -> normalized records + import job transaction
  -> reconciliation workflow

Any error / timeout / unsupported file / unavailable dependency
  -> remain quarantined or transition to rejected
  -> no parsing, no business-row persistence, no download
```

### Stage A — request authorization and intake

- Require a verified identity, active organization membership, the `imports.create` permission and an active client in that same organization.
- Apply request rate limits and concurrent-upload quotas before accepting the body.
- Accept only the documented CSV source types. Require the declared media type to be `text/csv`, but treat it as an untrusted hint, not proof of content.
- Enforce the byte cap while streaming. Abort immediately when the cap is exceeded; do not buffer an unbounded body in memory.
- Reject empty content, invalid UTF-8 (allowing a UTF-8 BOM only if the parser contract retains that behavior), NUL bytes, malformed CSV and unsupported header layouts.
- Treat the original filename as untrusted metadata: normalize for display, strip path components/control characters, cap its length, and never interpolate it into a filesystem path, SQL, object key or response header without safe encoding.
- Compute SHA-256 server-side while streaming. Do not accept a client-provided digest as authoritative.
- Use an organization-scoped idempotency record. Same key + same client/source/content digest replays the same job; same key with different content or target returns 409.

### Stage B — private quarantine storage

The selected provider must support private buckets/containers, TLS, encryption at rest, server-side access control, object versioning or an equivalent immutable object identity, lifecycle controls and audit logs.

- Upload to a quarantine-only bucket/prefix inaccessible to browsers and normal application download paths.
- Use a random server-generated key with no tenant name, GSTIN, invoice number, filename or other business identifier in the key.
- Persist the provider object version/generation and server-computed SHA-256 in the metadata record.
- Deny public ACLs and anonymous access at the account/project and bucket/container levels.
- The API must not issue a signed URL for quarantine objects.
- If object storage succeeds but the database transaction fails, enqueue/record a compensating deletion; a periodic orphan sweeper must reconcile storage inventory against metadata without exposing object contents.
- If metadata commits but object upload fails, the record remains non-processable and transitions to a terminal/retryable failure state under a bounded retry policy.

### Stage C — malware scanning and content verification

- A separately deployed worker reads only the exact quarantine object version recorded in metadata.
- The scanner service and signature database must be configured, monitored and updated. Record scanner product/version, signature database version or timestamp, scan start/completion time, verdict, and the exact object version + SHA-256 scanned.
- A clean verdict is accepted only when the scanned digest and object version exactly match the metadata record and the scanner reports a positive successful completion.
- Malware detected, malformed scanner output, unsupported file, timeout, crash, unavailable scanner or digest mismatch must never become clean.
- Scanner retries are bounded and idempotent. Repeated transient errors remain quarantined; policy exhaustion marks the job rejected/failed and raises an operational alert.
- The scanner worker runs with least privilege, no public ingress, bounded CPU/memory/time, restricted network egress and read-only access to quarantine objects. It must not have tenant-wide database access.
- CSV is not an executable format, but it can still contain hostile text, parser edge cases and spreadsheet formula payloads. Malware scanning does not replace parser hardening or formula-safe export encoding.

### Stage D — isolated parsing and business persistence

- Only a clean, digest-matched object version can enter parsing.
- Parse in a separate bounded worker/process with strict memory, CPU, wall-clock, row-count and byte limits. Do not run arbitrary user-supplied code or evaluate formulas.
- Use the exact versioned parser contract. Persist parser version, source type, digest, row counts and structured validation summary.
- Invalid rows must be reported without logging raw taxpayer values. No partially accepted import may be represented as fully successful.
- Commit normalized records and the final import status atomically. A crash must not leave a completed job with missing rows or duplicate rows.
- The existing parser's supported template is not a native GST portal export specification. CA-reviewed schemas and rules remain a separate mandatory gate.

### Stage E — authorized retrieval and lifecycle

- Raw objects remain private. Normal application users do not receive bucket credentials or permanent URLs.
- If a future user download is required, authorize the exact organization/client/file on the server, require a clean state, issue a narrowly scoped short-lived URL or proxy stream, and audit the access. Do not provide a retrieval route until these checks exist.
- Define retention by data category and contract. Expiry must delete the object and associated metadata/derived data according to an approved schedule, while respecting documented legal holds and backup expiry.
- Deletion must be idempotent and retryable. Failed deletion creates an alert and remains visible in an operational queue; do not silently mark a still-present object deleted.
- Define orphan cleanup, backup lifecycle, data export, customer deletion requests and incident/legal-hold procedures before customer data is accepted.

## 4. State machine

Allowed lifecycle:

| Current state | Next state | Actor / condition |
|---|---|---|
| `quarantined` | `pending_scan` | Trusted intake transaction confirms private object version + metadata |
| `pending_scan` | `clean` | Trusted scanner worker; successful verdict and exact digest/version match |
| `pending_scan` | `rejected` | Malware, unsupported content, digest mismatch or exhausted retry policy |
| `quarantined` | `rejected` | Intake validation fails before processing |
| `clean` | `deleted` | Retention/deletion worker confirms object deletion |
| `rejected` | `deleted` | Retention/deletion worker confirms object deletion |

No transition from `deleted` is allowed. No client/API request may directly set `clean`, scanner metadata, or a terminal state. A re-scan after scanner-signature updates should create a new scan-attempt record; it must not rewrite historical evidence. If policy requires revalidation, the file becomes non-processable until the new attempt succeeds.

A future database migration must enforce valid state transitions through a narrow trusted operation, not broad table UPDATE grants. It must record append-only transition/scan events with actor/service identity and correlation ID. The existing POC's `scan_state` check constraint alone does not enforce this state machine.

## 5. Metadata model required before implementation

The future production model should include, at minimum:

- `source_file_id`, `organization_id`, `client_id`
- provider and bucket/container identifier (configuration reference only; never credentials)
- opaque object key and immutable object version/generation
- original filename as sanitized display-only metadata
- declared content type and server-detected content type
- byte size and server-computed SHA-256
- source type and idempotency key/reference
- lifecycle state and timestamps
- scanner identity/product, scanner version, signature database version/time
- scan verdict, scanned digest, scanned object version, scan start/end and bounded failure code
- parser version, validation summary, row counts and import-job relationship
- retention policy identifier, expiry, deletion-requested/deleted timestamps and legal-hold reference
- created/updated timestamps and correlation ID

Do not put raw file bytes, access tokens, signed URLs, full CSV rows or customer-identifying values in this metadata record. Store scan attempts and state transitions in append-only event records.

## 6. Provider and deployment decisions required

Implementation of the production adapters is blocked until the owner approves:

1. Object-storage provider and exact region/data residency.
2. Private bucket/container policy, encryption key ownership and versioning behavior.
3. Malware-scanning product/service, update policy, service availability target and failure behavior.
4. Worker runtime, network boundaries, resource limits and queue/retry mechanism.
5. Retention periods, deletion SLA, backup expiry and legal-hold process.
6. Expected file volume, concurrent uploads, maximum daily throughput and cost ceiling.

Do not select a paid provider, create accounts, provision resources or enable billing without explicit approval. A local fake adapter may be used in unit tests only; it must never be enabled in staging/production or return a production clean verdict.

## 7. Required tests and release evidence

### API and authorization
- Unauthenticated, inactive-member, wrong-role, wrong-tenant and wrong-client uploads are rejected before storage writes.
- A user cannot read, scan, download, delete or change the state of another tenant's object.
- Client-supplied filename, path, content type, digest, object key, scan state and scanner metadata cannot influence storage location or clean status.
- Missing/invalid Content-Length and chunked bodies cannot exceed the configured byte cap.
- Rate, concurrency and per-tenant quotas are enforced.

### Storage contract
- Private access is denied anonymously and across tenants.
- Object version and digest remain stable between upload, scan and parse.
- Storage outage, partial upload, database outage and orphan cleanup are tested.
- No public URL or long-lived credential is emitted in API responses/logs.

### Scanner contract
- Only a positive clean verdict for the exact version/digest permits parsing.
- Malware, unsupported type, scanner timeout, crash, unavailable service, malformed response, stale signature database and digest mismatch all fail closed.
- Retry exhaustion and alerting are verified.
- Scanner worker permissions are tested independently.

### Parser and lifecycle
- No business rows are written before a clean verdict.
- Malformed/oversized/row-bomb CSV and parser timeouts are bounded.
- Idempotent retries and concurrent first requests produce one file/job.
- Retention, deletion, legal hold, backup expiry and orphan cleanup are repeatable and auditable.
- Logs and traces are checked for absence of taxpayer data, tokens and signed URLs.

### Release approval
- Run PostgreSQL integration tests with the exact production role, RLS policies, pooler and worker identity.
- Independent review of storage IAM, worker isolation, scanner integration, state transitions, tenant access and deletion behavior.
- Demonstrate restore and incident-response drills.
- No unresolved critical/high findings.
- Explicit owner approval before any real-data staging or production access.

## 8. Implementation sequence

1. Approve provider, region, scanner, worker/queue, retention and cost decisions.
2. Design and test the production metadata/event schema and least-privilege worker roles.
3. Implement provider-backed quarantine adapter and compensating cleanup.
4. Implement isolated scanner worker and immutable verdict verification.
5. Move parsing behind the clean-state gate; add parser worker and atomic persistence.
6. Implement authorized retrieval only if required, plus retention/deletion and orphan cleanup.
7. Add integration, failure-injection, tenant-isolation and operational tests.
8. Complete independent security, privacy and CA reviews before a controlled real-data pilot.

## 9. Current release decision

**NO-GO for real customer/taxpayer data.** This document is a design baseline, not an implementation or security certification. Keep the current development-only guard and synthetic fixtures. Do not claim malware scanning, quarantine, secure retention or production readiness until the actual provider-backed controls and evidence above exist.

## 10. Synthetic scan-evidence schema experiment (migration 019)

Migration `019_immutable_file_scan_evidence.sql` adds a metadata-only append-only ledger for future scan attempts. Each attempt is tenant/client/file-bound and records:
- expected immutable object version and server-computed SHA-256;
- scanner-reported object version and SHA-256;
- scanner product/version and signature-database version;
- a bounded verdict (`clean`, `rejected`, or `error`), failure code, timestamps and correlation ID.

The POC adds `source_files.storage_object_version` as the future intake identity field. A before-insert trigger rejects evidence unless its expected object version and SHA-256 match that authoritative source-file metadata; after evidence exists, a second trigger prevents rewriting the source object identity. The database also rejects a `clean` evidence row unless the scanner-reported version and digest exactly match the expected values. Attempts are unique by source file and attempt number. UPDATE/DELETE are rejected by a trigger. The table has forced RLS, no application-facing policies, and no privileges for `finance_helper_app`; PostgreSQL CI checks these boundaries.

**This does not implement scanning and does not permit a clean-state transition.** No worker or scanner principal is authorized to write the ledger. The quarantine-only guard in migration 018 remains authoritative. The evidence table is a schema contract to be reviewed against the eventual provider's immutable version semantics; it must not be treated as production evidence or a substitute for provider-backed integration. Any future scanner role and narrowly scoped transition operation require independent security review and their own negative tests.



## 8. Optional adapter implementation (not deployed)

The code now includes `backend/app/storage/aws_s3.py` and `backend/app/storage/clamav.py`.

- AWS S3 configuration is disabled unless `FINANCE_HELPER_STORAGE_PROVIDER=aws_s3` is explicitly set. It rejects long-lived static AWS access keys and expects workload identity.
- The bucket validation method requires versioning, all four S3 public-access-block settings, BucketOwnerEnforced ownership, and SSE-KMS using the configured dedicated key.
- Uploads use random quarantine keys, opaque binary content type, KMS encryption, server-side SHA-256 and a returned non-null version ID. No ACL or presigned-URL method exists.
- Reads request the exact version and independently verify byte count and SHA-256. Deletion requests the exact version and rejects a mismatched provider receipt.
- The ClamAV client uses bounded INSTREAM chunks, a bounded socket timeout, verifies the input against authoritative size/digest metadata, checks scanner/signature metadata before and after scanning, and accepts only the exact `stream: OK` response as clean. Malware findings are rejected; malformed/unknown responses and unavailable scanners fail closed.
- Scanner signature dates are interpreted as UTC; the deployed ClamAV container/host must run with UTC timezone. This adapter does not create a database transition or persist evidence.

These modules are adapters, not a complete upload-to-processing pipeline. The existing `POST /api/v1/imports` endpoint still parses and persists normalized rows directly in the explicitly enabled development POC and retains no original bytes. Do not connect it to real data. A separately reviewed worker must join database claims, exact-version reads, scanning, lease-fenced evidence persistence and parser authorization before any real file processing is permitted.

The synthetic adapter tests are in `tests/test_private_quarantine_adapters.py`; CI runs them as part of the backend suite.


## 9. Worker orchestration code (not deployed)

`backend/app/workers/file_scan_worker.py` now implements a one-job worker step that:
1. claims one PostgreSQL job and commits the lease before network I/O;
2. reads only the exact S3 object version and verifies size/SHA-256;
3. scans the verified bytes with the ClamAV client;
4. checks scanner evidence against the authoritative object identity and validates clean evidence freshness/timing;
5. submits clean/rejected evidence through the lease-fenced database function, or releases a failed claim through the retry function.

Storage/scanner/provider exceptions are mapped to fixed bounded failure codes; raw provider messages and scanner output are not returned. Database failures during evidence persistence leave the lease to expire for safe retry. Migration 022 dead-letters jobs after five claimed attempts. Unit tests use synthetic fixtures and fake provider/daemon/database ports.

The worker library now has a dedicated process entrypoint at `backend/app/workers/run_file_scanner.py`. It performs startup validation, assumes the NOLOGIN scanner role, checks the private S3 bucket and ClamAV metadata, polls one leased job at a time, and reconnects after transient database loss. It is not deployed. It still needs a reviewed workload deployment, a least-privilege database login granted membership in the NOLOGIN scanner role, AWS task/instance/web-identity role, private network access to ClamAV, secret-free deployment configuration, alerting and an approved replay process for dead-letter jobs.


See `docs/77-private-scanner-worker-deployment-runbook.md` for the exact configuration and remaining infrastructure gates. Remote ClamAV endpoints require TLS CA validation and mutual TLS; a loopback sidecar is the only non-TLS mode.


## 10. Development quarantine intake integration

The optional `POST /api/v1/imports/quarantine` route now provides a complete development-only intake boundary: verified tenant authorization, active-client check, 4 MiB streamed request cap, organization-scoped idempotency, private S3 upload, immutable object-version metadata insert and sanitized audit event. It never parses the uploaded bytes. The old direct parser endpoint is disabled whenever quarantine storage is configured. A separate least-privilege intake dispatcher enqueues quarantined metadata; a distinct scanner worker claims and scans it.

The upload/metadata sequence uses best-effort exact-version compensation if the database insert/audit step fails. Migration 024 and `run_orphan_reconciler` add a separate old-version inventory process that checks each candidate against the narrow database reference function before exact-version deletion. This reduces orphan risk but is not a durable deletion journal and still requires operational evidence, monitoring and independent review. Migration 025 adds a separate clean-only leased parser/normalization worker; it rechecks the exact immutable version and digest, then atomically persists normalized rows and audit history. Both processes are implemented as code only and remain undeployed.

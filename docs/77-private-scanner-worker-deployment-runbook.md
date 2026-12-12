# Private Scanner Worker Deployment Runbook

- Status: **deployment specification only; no worker, bucket, scanner daemon, IAM role or database service principal has been provisioned**
- Scope: dedicated scanner process for the synthetic Finance Helper POC.
- Data policy: do not use customer, GST, invoice, bank or taxpayer data.

## 1. Intake and worker entrypoints

The development-only API exposes `POST /api/v1/imports/quarantine` when the optional private S3 adapter is explicitly configured. It requires the same verified tenant authorization, active client, 4 MiB request cap and organization-scoped idempotency key as the import flow. It stores opaque bytes in the private bucket, persists the immutable object version and SHA-256 in `source_files`, and appends a sanitized `source_file.quarantined` audit event. It does not parse the file. While quarantine storage is configured, the legacy in-process `POST /api/v1/imports` parser is disabled.

A separate intake dispatcher runs:

```bash
python -m backend.app.workers.run_file_intake_dispatcher
```

It has database access only through the NOLOGIN intake-worker role and enqueues eligible quarantined records. It has no bucket or scanner credentials. The scanner worker runs:

```bash
python -m backend.app.workers.run_file_scanner
```

It has a separate LOGIN principal granted only the NOLOGIN scanner-worker role, plus workload identity for exact-version object reads and private ClamAV access.

The API intake path performs best-effort exact-version deletion if metadata/audit insertion fails. A scheduled orphan inventory/reconciliation process is still required to cover a database commit failure after the request handler returns or a failed compensation. Do not treat best-effort compensation as a complete orphan-cleanup guarantee.

## 2. Worker entrypoint

The worker can be started with:

```bash
python -m backend.app.workers.run_file_scanner
```

It performs startup checks before polling:
1. loads an explicitly configured PostgreSQL connection with TLS;
2. assumes `finance_helper_scanner_worker` using `SET ROLE` and verifies that the effective role is neither superuser nor `BYPASSRLS`;
3. creates the optional AWS S3 adapter using an approved workload identity;
4. verifies bucket versioning, all four public-access-block settings, BucketOwnerEnforced ownership and the dedicated SSE-KMS key;
5. creates the ClamAV client and verifies its engine/signature metadata.

It processes one leased job at a time. When the queue is empty it sleeps; transient PostgreSQL connection loss triggers a bounded reconnect loop. SIGTERM/SIGINT request graceful shutdown.

## 3. Required environment

Set values in the deployment platform's secret/configuration manager, never in GitHub files or image layers.

| Variable | Requirement |
|---|---|
| `FINANCE_HELPER_ENV` | `production` |
| `FINANCE_HELPER_DATABASE_URL` | Dedicated PostgreSQL login URL; remote connections must use TLS. Prefer `sslmode=verify-full` with trusted CA. |
| `FINANCE_HELPER_STORAGE_PROVIDER` | Explicitly `aws_s3`; no default provider |
| `FINANCE_HELPER_S3_BUCKET` | Dedicated private quarantine bucket |
| `AWS_REGION` | Approved AWS region |
| `FINANCE_HELPER_S3_KMS_KEY_ID` | Dedicated customer-file encryption key identifier |
| AWS workload identity | ECS task role, EC2 instance role or web-identity role; static keys and shared profiles are rejected |
| `FINANCE_HELPER_CLAMAV_HOST` | Loopback sidecar host, or remote scanner endpoint with mutual TLS |
| `FINANCE_HELPER_CLAMAV_PORT` | Optional; defaults to 3310 |
| `FINANCE_HELPER_CLAMAV_TIMEOUT_SECONDS` | Optional; defaults to 15 seconds |
| `FINANCE_HELPER_CLAMAV_TLS_CA_FILE` | Required for remote scanner endpoints |
| `FINANCE_HELPER_CLAMAV_TLS_CERT_FILE` / `...TLS_KEY_FILE` | Required as a pair for remote scanner endpoints |
| `FINANCE_HELPER_SCANNER_POLL_SECONDS` | Optional 1–60 seconds; defaults to 3 |
| `FINANCE_HELPER_SCANNER_RECONNECT_SECONDS` | Optional 2–300 seconds; defaults to 10 |
| `FINANCE_HELPER_ORPHAN_GRACE_HOURS` | Optional 24–720 hours; defaults to 48 |
| `FINANCE_HELPER_ORPHAN_BATCH_SIZE` | Optional 1–500 versions; defaults to 100 |
| `FINANCE_HELPER_ORPHAN_POLL_SECONDS` | Optional 60–86400 seconds; defaults to 3600 |

The ClamAV daemon must use UTC timezone because its VERSION protocol does not include an explicit timezone. For a loopback sidecar, the worker and scanner must share the same isolated task/pod network namespace. A remote daemon requires mutual TLS and a private network route.

## 4. Database service principals

Create separate LOGIN principals for the intake dispatcher and scanner worker. The intake dispatcher login is granted membership only in `finance_helper_intake_worker`; the scanner login is granted membership only in `finance_helper_scanner_worker`. Neither may be superuser or BYPASSRLS. The API uses its existing application role through the verified tenant transaction.

Create a dedicated LOGIN principal through the approved database administration process and grant it membership in the existing NOLOGIN `finance_helper_scanner_worker` role. Do not grant superuser, `BYPASSRLS`, schema ownership, broad table privileges or membership in API/retention/compliance roles. The worker immediately executes `SET ROLE finance_helper_scanner_worker` and exits if the effective role does not match.

Do not reuse the API database credential. Store the login credential in the deployment secret manager and rotate it under an approved schedule.

## 5. AWS bucket and IAM

- Dedicated bucket; block all public access at account and bucket levels.
- Enable versioning and BucketOwnerEnforced ownership.
- Enforce SSE-KMS with a dedicated key and deny unencrypted writes.
- Restrict IAM to the exact bucket/prefix and required object-version operations. Do not grant bucket administration, public-policy changes, arbitrary KMS administration or account-wide access.
- Separate API intake identity, scanner worker identity and retention worker identity. This worker should read exact versions and delete nothing.
- Enable CloudTrail data events or the selected provider's equivalent object-level audit trail.
- Configure lifecycle only after retention/legal-hold policy and backup deletion semantics are approved; do not use automatic bucket expiry as a substitute for the database legal-hold workflow.

## 6. ClamAV service

- Run a supported, patched ClamAV release in an isolated service/sidecar with a bounded memory/CPU limit and a controlled signature update process.
- The worker accepts only parseable VERSION metadata and a strict INSTREAM verdict. Unknown output is not clean.
- Keep the scanner network endpoint inaccessible from browsers and ordinary API workloads.
- Alert on scanner unavailability, stale signatures, malformed responses and dead-letter jobs.
- Define a human-approved replay procedure for dead-letter jobs. Do not automatically reset them.

## 7. Runtime hardening and observability still required

Before deployment, provide:
- non-root container, read-only root filesystem, no shell/package manager in runtime image, resource limits and patched base image;
- outbound network allowlist to PostgreSQL, S3/KMS and ClamAV only; no inbound listener;
- worker replica/concurrency limits and lease-duration review against real scan duration;
- sanitized metrics for queue age, attempts, clean/rejected/error counts, dead-letter count, storage failures and scanner latency;
- alert ownership, on-call runbook, credential rotation and emergency stop procedure;
- private storage backup/restore and deletion/retention verification;
- independent security review and legal/privacy approval.

## 8. Go-live prohibition

The current code is not a deployment. No provider account, bucket, KMS key, IAM roles, database logins, ClamAV daemon, worker compute, monitoring or backups have been configured. The new quarantine endpoint is development-only and is not authorized for real financial files. A separate orphan reconciler and clean-file parser/normalization worker are now implemented as code and covered by synthetic CI, but neither is deployed. A clean scan only permits the separate parser queue to consider that immutable version; it does not mean the import has completed. Keep all fixtures synthetic and do not expose the app to real financial data.


## 9. Quarantine orphan reconciler

A separate process can inventory old object versions under the exact `quarantine/` prefix:

```bash
python -m backend.app.workers.run_orphan_reconciler
```

It requires a distinct LOGIN principal granted only the NOLOGIN `finance_helper_orphan_reconciler_worker` role. The role has no direct access to `source_files`; it can call only a SECURITY DEFINER function that answers whether an exact storage-key/object-version pair is registered. The process uses the same reviewed private S3 adapter and verifies bucket controls before listing or deleting.

Defaults are deliberately conservative: a 48-hour minimum grace period (configurable only from 24 to 720 hours), maximum 500 versions per batch, and a one-hour polling interval. The worker first checks every candidate against PostgreSQL; any database lookup failure aborts the batch before deletion. It deletes only unregistered, old, non-delete-marker immutable versions, and verifies each provider deletion receipt. It logs aggregate counts only, never keys or tenant data.

The provider identity needs narrowly scoped `s3:ListBucketVersions` on the dedicated bucket prefix and `s3:DeleteObjectVersion` on quarantine objects. It must not have bucket-policy, KMS administration, or general bucket write permissions. This is still a POC: an independent review must approve the orphan policy, operational alerting, and durable deletion evidence before production.


## 10. Clean-file parser/normalization worker

The post-scan import worker runs separately:

```bash
python -m backend.app.workers.run_clean_file_imports
```

It assumes only the NOLOGIN `finance_helper_parser_worker` role, uses the same private S3 adapter to read exact immutable object versions, and does not have ClamAV or object-delete permissions. The database only enqueues source files whose scan state is `clean`, whose uploader identity and idempotency metadata exist, and which have no active deletion workflow. The worker independently verifies object version, byte size and SHA-256 before calling the existing deterministic CSV parser.

Normalized rows, validation summary, import history, source-record rows and the uploader-attributed audit event are committed in one lease-fenced database transaction. Malformed CSV receives a safe generic validation error; storage or internal worker failures use bounded retries and dead-letter after five claims. The parser worker has no direct table grants and submits work only through narrow SECURITY DEFINER routines.

The parser worker environment also accepts `FINANCE_HELPER_IMPORT_PARSER_POLL_SECONDS` (1–60, default 3) and `FINANCE_HELPER_IMPORT_PARSER_RECONNECT_SECONDS` (2–300, default 10). Its database principal must be separate from the API, scanner, intake and orphan-reconciler principals. Its storage identity should have only exact-version object read access for the quarantine prefix; it must not delete or write objects.


## 11. Durable orphan deletion journal (migration 026)

The orphan reconciler now records aged inventory candidates before deletion in the PostgreSQL `quarantine_orphan_deletion_journal`. The worker calls only narrow database functions; it cannot directly read or mutate the journal table. The database enforces a 24-hour first-seen grace period, repeats exact key/version registration checks at claim and completion, grants short leases, fences completion with the lease token, stores a digest of the provider receipt, retries failures and dead-letters after five claims.

The worker deletes only a version returned by the journal claim function. If the provider receipt does not identify the exact claimed version, the worker records a generic retryable failure. The worker logs aggregate counts only.

CI exercises journal creation, grace-period blocking, claims, stale-token rejection, mismatched-receipt rejection, retry and successful receipt persistence with synthetic fixtures. This remains undeployed POC code: no AWS bucket, workload identity, database login, monitoring, alerting or independent operational review has been provisioned.

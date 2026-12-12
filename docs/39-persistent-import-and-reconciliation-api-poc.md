# Persistent Import and Reconciliation APIs (Development POC)

- Status: **development-only integration against the synthetic PostgreSQL POC**
- Import route: `POST /api/v1/imports?client_id=...&source_type=gstr2b|purchase_register`
- Import history: `GET /api/v1/imports` and `GET /api/v1/imports/{job_id}`
- Reconciliation route: `POST /api/v1/reconciliation/runs`
- Run history: `GET /api/v1/reconciliation/runs?client_id=...`
- Run detail: `GET /api/v1/reconciliation/runs/{run_id}`

## Import lifecycle

The upload endpoint accepts only the documented Finance Helper CSV template as UTF-8 `text/csv`, bounded to 4 MiB and 5,000 rows. It validates rows with the existing conservative Pydantic invoice schema, stores normalized JSONB records with their original CSV row numbers, and persists the import job, counts, validation summary, SHA-256 digest, idempotency fingerprint and audit event in one authorized tenant transaction.

- Requires `imports.create`; reads are protected by `reconciliation.read`.
- `Idempotency-Key` is mandatory and unique within an organization. A transaction-scoped advisory lock serializes first-use requests for the same organization/key before the existing-job lookup, so concurrent identical submissions converge on one job instead of racing into a unique-constraint failure. Reusing it with the same client, source type and exact file content returns the original job. Reusing it with different input returns 409.
- Valid rows are persisted; invalid physical source line numbers/messages are retained in a bounded validation summary (up to 50 errors plus a truncation flag). Quoted multiline fields do not shift later row references.
- An import with no valid rows is persisted as failed with `no_valid_records`; it creates no source records.
- Client must be active and visible to the authorized organization.
- Upload bytes are parsed in memory and discarded. **No original file bytes are retained and no private object-storage implementation exists.** The stored digest and byte count are metadata, not a file backup.

## Reconciliation lifecycle

The run endpoint accepts one completed GSTR-2B import and one completed purchase-register import belonging to the same active client and authorized organization. It reloads normalized records from PostgreSQL, applies the existing deterministic `conservative-key-match-v0.1` rules, and persists the run, match results, exception cases and audit event in the same transaction.

- Requires `reconciliation.run`; run and match reads require `reconciliation.read`.
- `Idempotency-Key` is serialized with a transaction-scoped advisory lock keyed by organization and key before lookup. The lookup is explicitly organization-scoped, so concurrent first submissions converge on one run and key reuse is isolated between organizations.
- The idempotency fingerprint includes client, both import IDs and the rules version.
- Each result stores source-record IDs, source-row numbers, match key, compared-field differences and explanation.
- Non-exact classifications create one open exception case per deterministic result key.
- Duplicate candidate groups preserve all source-record IDs and row numbers in the JSONB lineage summary; the relational left/right ID columns retain one representative from each side.
- A different payload under an existing idempotency key returns 409.
- The output is a comparison workpaper only, not an ITC eligibility determination, GST filing or tax opinion.

## Atomicity and retry behavior

The current implementation runs synchronously inside the authorized transaction. Import job creation, normalized rows, final status and audit event commit together. Reconciliation run creation, match rows, generated exceptions, completion state and audit event also commit together. An unexpected failure rolls the transaction back rather than leaving a partially completed job. A separate background worker/queue and recoverable multi-transaction processing lifecycle are not implemented.

## Test coverage

CI uses synthetic PostgreSQL fixtures to exercise:
- successful and all-invalid imports;
- normalized source-row persistence and bounded validation summary;
- same-input idempotent replay, conflicting idempotency-key reuse and concurrent first-use submissions producing exactly one import job;
- rejection of imports to archived clients;
- cross-tenant invisibility of import jobs and normalized source rows under a separately authenticated active organization;
- reconciliation of two persisted import jobs;
- exact source-row/source-record lineage, differences and generated exceptions;
- idempotent run replay, mismatched request rejection and cross-client input rejection.

## Hard limitations

These endpoints return 503 outside explicit `FINANCE_HELPER_ENV=development` and use the experimental `finance_helper_poc` schema. The POC does not provide secure original-file storage, malware scanning, native GST portal/ERP import formats, production migrations, a background queue, backup/restore, CA-reviewed tax rules or production deployment. Do not use real taxpayer/client data.


## CSV parser correctness hardening (2026-12-10)

The shared parser tracks the physical starting line of each logical CSV record, including records whose quoted fields span multiple physical lines. Malformed quoted headers and malformed record structure are converted to controlled HTTP 422 responses. Unit tests cover encoding, null bytes, header shape, extra values, invalid amounts and the maximum record count. These tests verify parser boundaries, not tax-rule correctness or production security certification.


## HTTP upload boundary regression coverage (2026-12-11)

The route-level boundary tests in `tests/test_import_upload_endpoint_guards.py` cover media-type rejection before body consumption, CSV media-type parameters, declared and chunked-body size enforcement, early stream termination, empty-body rejection, idempotency-key syntax rejection before database access, and delegation of accepted bytes to the persistence service. This is API-function boundary coverage only; it does not prove production proxy limits, malware scanning, storage security or authorization configuration.

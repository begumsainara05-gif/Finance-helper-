# Backend foundation

The API uses FastAPI and follows the documented modular-monolith direction.

## Local development

From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
FINANCE_HELPER_ENV=development uvicorn backend.app.main:app --reload
```

On Windows, activate with `.venv\\Scripts\\activate`, then set `$env:FINANCE_HELPER_ENV="development"` in PowerShell before starting Uvicorn. Interactive API docs are available at `/api/docs` only in explicit development mode; the process health check is `/api/v1/health`.

## Current development-only API boundary

The current API includes these paths:

- `GET /api/v1/health` — process health only; it does not prove database, identity-provider, storage or downstream dependency readiness.
- `POST /api/v1/reconciliation/imports/preview?source_type=gstr2b|purchase_register` — bounded standard-template CSV validation and preview; request bytes and parsed rows are discarded after the request.
- `POST /api/v1/reconciliation/preview` — stateless, conservative invoice-key comparison using JSON input.
- `POST /api/v1/imports?client_id=<uuid>&source_type=gstr2b|purchase_register` — authenticated, tenant-authorized development POC that validates a bounded `text/csv` request and persists normalized rows plus import metadata in the configured PostgreSQL POC schema. It requires an `Idempotency-Key` header. Original file bytes are not retained.
- `GET /api/v1/imports` and `GET /api/v1/imports/{job_id}` — tenant-scoped import history and metadata for the development POC.

The import-persistence routes require an explicitly configured development environment and authorized tenant context. Their database schema, identity mapping and tenant/RLS integration remain a synthetic-data proof of concept. A configured PostgreSQL pool is opened during application startup; a configured but unreachable/invalid database causes startup to fail. Without a database URL, persistent routes cannot operate.

## Security and data limitations

This backend is **not approved for real customer, GST or taxpayer data**. The development persistence path parses CSV in the API request process and writes normalized records directly to the POC database. It does not provide private object-storage quarantine, malware scanning, isolated parser execution, production retention/deletion guarantees, customer-grade account recovery or server-side session revocation. The stateless preview endpoints also have no persistence. Do not expose this foundation as a production API or send real taxpayer data to it.

CORS defaults to local development origins only when `FINANCE_HELPER_ENV=development`; otherwise the default allowlist is empty. Wildcard origins are rejected and browser credentials are disabled. Configure exact origins per environment. Responses include baseline no-store and browser security headers. API docs/OpenAPI are disabled unless explicit development mode is set.

See [the preview API contract](../docs/16-import-and-reconciliation-preview.md), [secure file-ingestion design](../docs/64-secure-file-ingestion-design.md), [current development status and release gates](../docs/48-current-development-status-and-release-gates.md), and [the production-readiness gap audit](../docs/63-production-readiness-gap-audit.md) for scope, limitations and release blockers.

Optional adapter code now exists in `backend/app/storage/aws_s3.py` and `backend/app/storage/clamav.py`; it is disabled unless explicitly configured and is not wired into the import route. It does not imply a deployed bucket, scanner or worker. See `docs/64-secure-file-ingestion-design.md` and `docs/65-scanner-worker-contract.md`.


## Optional quarantine adapters (not enabled by default)

- `backend/app/storage/aws_s3.py`: opt-in private S3 adapter requiring workload identity, versioning, public-access blocks, BucketOwnerEnforced ownership and SSE-KMS.
- `backend/app/storage/clamav.py`: bounded ClamAV INSTREAM scanner client with strict response and signature metadata validation.
- `backend/app/workers/file_scan_worker.py`: one-job orchestration joining the PostgreSQL lease, exact-version object read, scan and lease-fenced result persistence; `python -m backend.app.workers.run_file_scanner` is the dedicated process entrypoint. See `docs/77-private-scanner-worker-deployment-runbook.md` for the deployment contract.

These are code integrations covered by synthetic tests, not provisioned infrastructure. The import route is still the development-only direct parser and is not connected to object storage. Never use real customer/taxpayer files.


The development-only API also exposes `POST /api/v1/imports/quarantine` when the private S3 adapter is explicitly configured. It writes immutable quarantined object metadata and an audit event without parsing. The legacy in-process parser endpoint is disabled while quarantine storage is active. A separate dispatcher runs with `python -m backend.app.workers.run_file_intake_dispatcher`; it has only the intake database role and no storage/scanner credentials. See `docs/77-private-scanner-worker-deployment-runbook.md`.


A separate clean-file import worker can be run with `python -m backend.app.workers.run_clean_file_imports`. It only claims database records in `clean` scan state, reads the exact immutable object version through the private storage adapter, re-verifies digest/size, parses using the deterministic standard CSV parser and submits a lease-fenced result. It uses a distinct database role and has no direct table grants or object-delete permission. See `docs/77-private-scanner-worker-deployment-runbook.md`.

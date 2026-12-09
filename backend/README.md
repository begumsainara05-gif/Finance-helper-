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

On Windows, activate with `.venv\\Scripts\\activate`, then set `$env:FINANCE_HELPER_ENV="development"` in PowerShell before starting Uvicorn. Interactive API docs are available at `/api/docs` only in explicit development mode; the health check is `/api/v1/health`.

## Current boundary

The API provides:
- `GET /api/v1/health` for process health only.
- `POST /api/v1/reconciliation/imports/preview?source_type=gstr2b|purchase_register` for bounded standard-template CSV validation and preview.
- `POST /api/v1/reconciliation/preview` for stateless, conservative invoice-key comparison.

The preview endpoints and OpenAPI docs do not persist files or records and are disabled by default unless `FINANCE_HELPER_ENV=development` is explicitly set. They have no authentication, tenant authorization, database, malware scanner, quarantine storage or durable job/audit history. They are for local development with synthetic fixtures only. Do not expose this foundation as a production API or send real taxpayer data to it. CORS defaults are for local development; wildcard origins are rejected and browser credentials are disabled. Configure an exact origin allowlist per environment. Responses include baseline no-store and browser security headers.

See [the preview API contract](../docs/16-import-and-reconciliation-preview.md) for exact CSV headers, limits, rules and limitations.


The reconciliation JSON preview also rejects duplicate object keys and non-standard numeric constants (`NaN`, `Infinity`, `-Infinity`). Schema validation failures return structured HTTP 422 details. This is input hardening only; the API remains development-only, stateless, unauthenticated and synthetic-data-only.

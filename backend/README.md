# Backend foundation

The API uses FastAPI and follows the documented modular-monolith direction.

## Local development

From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.app.main:app --reload
```

On Windows, activate with `.venv\\Scripts\\activate`. API docs are available at `/api/docs`; health check is `/api/v1/health`.

## Current boundary

Only the process health endpoint exists. There is no database connection, authentication, tenant authorization, upload endpoint, tax logic or persistent business data yet. Do not expose this foundation as a production API or send real taxpayer data to it. CORS defaults are for local development; configure an exact origin allowlist per environment.

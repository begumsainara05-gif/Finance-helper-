from contextlib import asynccontextmanager
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.routes.auth import router as auth_router
from backend.app.api.routes.audit import router as audit_router
from backend.app.api.routes.clients import router as clients_router
from backend.app.api.routes.exceptions import router as exceptions_router
from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.imports import router as imports_router
from backend.app.api.routes.reconciliation_runs import router as reconciliation_runs_router
from backend.app.api.routes.reconciliation import router as reconciliation_router
from backend.app.db.postgres import open_postgres_pool


def _is_development_poc() -> bool:
    return os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() == "development"


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Own the optional development-POC PostgreSQL pool for one app lifespan.

    The POC database is never connected in staging or production, even if a DSN
    is accidentally present. An explicitly supplied invalid/unreachable DSN in
    development aborts startup. The pool is always closed on shutdown.
    """
    application.state.postgres_pool = None
    database_url = os.getenv("FINANCE_HELPER_DATABASE_URL", "").strip()
    if _is_development_poc() and database_url:
        try:
            application.state.postgres_pool = await open_postgres_pool()
        except Exception:
            # Driver exceptions may contain connection details; never echo them.
            raise RuntimeError(
                "Database pool initialization failed; application startup aborted."
            ) from None
    try:
        yield
    finally:
        pool = application.state.postgres_pool
        application.state.postgres_pool = None
        if pool is not None:
            await pool.close()


is_development = _is_development_poc()

app = FastAPI(
    title="Finance Helper API",
    description="Development-only API for Finance Helper CSV validation and reconciliation previews.",
    version="0.1.0",
    docs_url="/api/docs" if is_development else None,
    openapi_url="/openapi.json" if is_development else None,
    redoc_url=None,
    lifespan=lifespan,
)

# Local browser origins are a development convenience only. Production is
# fail-closed and requires an explicit deployment-specific allowlist.
default_cors_origins = (
    "http://localhost:5173,http://127.0.0.1:5173" if is_development else ""
)
cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "FINANCE_HELPER_CORS_ORIGINS",
        default_cors_origins,
    ).split(",")
    if origin.strip()
]
if "*" in cors_origins:
    raise RuntimeError("Wildcard CORS origins are not allowed.")

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Idempotency-Key",
        "X-Organization-ID",
    ],
)

app.include_router(health_router, prefix="/api/v1")
app.include_router(imports_router, prefix="/api/v1")
app.include_router(reconciliation_runs_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(audit_router, prefix="/api/v1")
app.include_router(clients_router, prefix="/api/v1")
app.include_router(exceptions_router, prefix="/api/v1")
app.include_router(reconciliation_router, prefix="/api/v1")


@app.middleware("http")
async def add_baseline_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response

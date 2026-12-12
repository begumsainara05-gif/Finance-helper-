from contextlib import asynccontextmanager
import os
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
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
def _parse_cors_origins(raw_origins: str, *, development: bool) -> list[str]:
    """Validate exact browser origins; production origins must use HTTPS."""
    origins: list[str] = []
    for raw_origin in raw_origins.split(","):
        origin = raw_origin.strip()
        if not origin:
            continue
        if "*" in origin:
            raise RuntimeError("Wildcard CORS origins are not allowed.")
        try:
            parsed = urlparse(origin)
            hostname = parsed.hostname
            # Access .port to reject malformed or out-of-range ports.
            parsed.port
        except ValueError:
            raise RuntimeError("CORS origins must be valid exact origins.") from None
        local_development = (
            development and hostname in {"localhost", "127.0.0.1", "::1"}
            and parsed.scheme == "http"
        )
        if (
            parsed.scheme not in {"https", "http"}
            or not hostname
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.params
            or parsed.query
            or parsed.fragment
            or (parsed.scheme != "https" and not local_development)
        ):
            raise RuntimeError(
                "CORS origins must be exact HTTPS origins; HTTP is allowed only for local development."
            )
        normalized = f"{parsed.scheme}://{parsed.netloc}"
        if normalized not in origins:
            origins.append(normalized)
    return origins


default_cors_origins = (
    "http://localhost:5173,http://127.0.0.1:5173" if is_development else ""
)
cors_origins = _parse_cors_origins(
    os.getenv("FINANCE_HELPER_CORS_ORIGINS", default_cors_origins),
    development=is_development,
)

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


@app.exception_handler(RequestValidationError)
async def redact_request_validation_details(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Do not echo rejected request values or validator context to API clients."""
    return JSONResponse(
        status_code=422,
        content={"detail": "Request validation failed."},
    )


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

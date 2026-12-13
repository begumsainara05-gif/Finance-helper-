from contextlib import asynccontextmanager
import asyncio
import json
import logging
import os
import time
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis

from backend.app.api.routes.auth import router as auth_router
from backend.app.api.routes.audit import router as audit_router
from backend.app.api.routes.clients import router as clients_router
from backend.app.api.routes.exceptions import router as exceptions_router
from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.imports import router as imports_router
from backend.app.api.routes.reconciliation_runs import router as reconciliation_runs_router
from backend.app.api.routes.reconciliation import router as reconciliation_router
from backend.app.db.postgres import open_postgres_pool
from backend.app.storage.aws_s3 import S3QuarantineSettings, S3QuarantineStorage
from backend.app.security.rate_limit import (
    InMemorySlidingWindowRateLimiter,
    RedisSlidingWindowRateLimiter,
    rate_limit_hmac_key,
    validate_redis_url,
)
from backend.app.security.token_revocation import (
    InMemoryTokenRevocationStore,
    RedisTokenRevocationStore,
)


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
    application.state.quarantine_storage = None
    storage_provider = os.getenv("FINANCE_HELPER_STORAGE_PROVIDER", "").strip()
    if _is_development_poc() and storage_provider:
        try:
            quarantine_storage = S3QuarantineStorage(S3QuarantineSettings.from_env())
            await asyncio.to_thread(quarantine_storage.validate_bucket_security)
            application.state.quarantine_storage = quarantine_storage
        except Exception:
            raise RuntimeError(
                "Private quarantine storage initialization failed; application startup aborted."
            ) from None
    application.state.rate_limiter = (
        InMemorySlidingWindowRateLimiter() if _is_development_poc() else None
    )
    application.state.token_revocation_store = (
        InMemoryTokenRevocationStore() if _is_development_poc() else None
    )
    redis_client = None
    rate_limit_url = os.getenv("FINANCE_HELPER_REDIS_URL", "").strip()
    if rate_limit_url:
        try:
            safe_url = validate_redis_url(rate_limit_url, development=_is_development_poc())
            secret = rate_limit_hmac_key()
            redis_client = Redis.from_url(
                safe_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
                health_check_interval=30,
            )
            await redis_client.ping()
            application.state.rate_limiter = RedisSlidingWindowRateLimiter(redis_client, secret)
            application.state.token_revocation_store = RedisTokenRevocationStore(redis_client)
        except Exception:
            if redis_client is not None:
                await redis_client.aclose()
            raise RuntimeError(
                "Rate-limit service initialization failed; application startup aborted."
            ) from None
    database_url = os.getenv("FINANCE_HELPER_DATABASE_URL", "").strip()
    if _is_development_poc() and database_url:
        try:
            application.state.postgres_pool = await open_postgres_pool()
        except Exception:
            if redis_client is not None:
                await redis_client.aclose()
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
        if redis_client is not None:
            await redis_client.aclose()


is_development = _is_development_poc()
access_logger = logging.getLogger("finance_helper.access")

app = FastAPI(
    title="Finance Helper API",
    description="Development-only API for Finance Helper CSV validation and reconciliation previews.",
    version="0.1.0",
    docs_url="/api/docs" if is_development else None,
    openapi_url="/openapi.json" if is_development else None,
    redoc_url=None,
    lifespan=lifespan,
)
app.state.quarantine_storage = None
app.state.rate_limiter = (
    InMemorySlidingWindowRateLimiter() if is_development else None
)
app.state.token_revocation_store = (
    InMemoryTokenRevocationStore() if is_development else None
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
    started_at = time.perf_counter()
    # Never trust a caller-supplied correlation ID; generate an opaque ID here.
    request_id = uuid4().hex
    path = request.url.path
    is_auth_request = path.startswith("/api/v1/auth/")
    is_api_write = path.startswith("/api/v1/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}
    response = None
    if is_auth_request or is_api_write:
        limiter = getattr(request.app.state, "rate_limiter", None)
        if limiter is None and _is_development_poc():
            limiter = InMemorySlidingWindowRateLimiter()
            request.app.state.rate_limiter = limiter
        if limiter is None or (
            isinstance(limiter, InMemorySlidingWindowRateLimiter)
            and not _is_development_poc()
        ):
            response = JSONResponse(
                status_code=503,
                content={"detail": "Rate-limit protection is not configured."},
            )
        else:
            scope = "authentication" if is_auth_request else "api-write"
            limit = 30 if is_auth_request else 120
            client_host = request.client.host if request.client else "unknown"
            try:
                decision = await limiter.check(
                    scope,
                    client_host=client_host,
                    limit=limit,
                    window_seconds=60,
                )
                if not decision.allowed:
                    response = JSONResponse(
                        status_code=429,
                        content={"detail": "Too many requests. Please try again later."},
                        headers={"Retry-After": str(decision.retry_after_seconds)},
                    )
            except Exception:
                response = JSONResponse(
                    status_code=503,
                    content={"detail": "Rate-limit protection is temporarily unavailable."},
                )
    if response is None:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["X-Request-ID"] = request_id

    # Log only the registered route template and operational metadata. Never log
    # the raw URL, query string, request/response body, headers, IP or exception.
    route = request.scope.get("route")
    route_template = getattr(route, "path", "unmatched")
    access_logger.info(
        "api_request %s",
        json.dumps(
            {
                "event": "api_request",
                "request_id": request_id,
                "method": request.method,
                "route": route_template,
                "status_code": response.status_code,
                "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
            },
            separators=(",", ":"),
            sort_keys=True,
        ),
    )
    return response

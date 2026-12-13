import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.routes.auth import router as auth_router
from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.reconciliation import router as reconciliation_router

is_development = os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() == "development"

app = FastAPI(
    title="Finance Helper API",
    description="Development-only API for Finance Helper CSV validation and reconciliation previews.",
    version="0.1.0",
    docs_url="/api/docs" if is_development else None,
    openapi_url="/openapi.json" if is_development else None,
    redoc_url=None,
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
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)

app.include_router(health_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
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

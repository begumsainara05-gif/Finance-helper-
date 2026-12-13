"""Liveness and readiness endpoints with deliberately minimal disclosures."""
import os

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.app.security.rate_limit import RedisSlidingWindowRateLimiter
from backend.app.security.token_revocation import RedisTokenRevocationStore
from backend.app.storage.aws_s3 import S3QuarantineStorage

router = APIRouter(tags=["system"])


@router.get("/health", summary="Check API process availability")
def health_check() -> dict[str, str]:
    """Return process liveness only; this does not imply dependency readiness."""
    return {"status": "ok", "service": "finance-helper-api"}


@router.get("/ready", summary="Check whether the API may receive production traffic")
def readiness_check(request: Request) -> JSONResponse:
    """Fail closed until every production persistence/security dependency is ready.

    Development mode deliberately reports preview readiness, not production
    readiness. Production responses expose only boolean dependency checks and
    never return DSNs, bucket names, Redis details, credentials or exception text.
    """
    development = os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() == "development"
    if development:
        return JSONResponse(
            status_code=200,
            content={
                "status": "ready",
                "mode": "development_preview",
                "checks": {"production_dependencies": "not_applicable"},
            },
        )

    state = request.app.state
    pool = getattr(state, "postgres_pool", None)
    limiter = getattr(state, "rate_limiter", None)
    revocations = getattr(state, "token_revocation_store", None)
    storage = getattr(state, "quarantine_storage", None)
    checks = {
        "database": pool is not None and getattr(pool, "closed", True) is False,
        "distributed_rate_limit": isinstance(limiter, RedisSlidingWindowRateLimiter),
        "distributed_token_revocation": isinstance(revocations, RedisTokenRevocationStore),
        "private_quarantine_storage": (
            isinstance(storage, S3QuarantineStorage)
            and getattr(storage, "_bucket_validated", False) is True
        ),
    }
    ready = all(checks.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "mode": "production",
            "checks": checks,
        },
    )

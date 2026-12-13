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
async def readiness_check(request: Request) -> JSONResponse:
    """Fail closed until every production persistence/security dependency responds.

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

    # Presence/type checks alone can leave a dead pooled connection or Redis
    # outage marked ready. Perform bounded, read-only dependency probes instead.
    database_ready = False
    if pool is not None and getattr(pool, "closed", True) is False:
        try:
            async with pool.connection(timeout=1.0) as connection:
                cursor = await connection.execute("SELECT 1")
                database_ready = await cursor.fetchone() == (1,)
        except Exception:
            database_ready = False

    rate_limit_ready = False
    if isinstance(limiter, RedisSlidingWindowRateLimiter):
        try:
            rate_limit_ready = bool(await limiter._redis.ping())
        except Exception:
            rate_limit_ready = False

    revocation_ready = False
    if isinstance(revocations, RedisTokenRevocationStore):
        try:
            revocation_ready = bool(await revocations._redis.ping())
        except Exception:
            revocation_ready = False

    # Bucket security is validated at adapter initialization. Re-running the
    # multi-call S3 policy audit on every orchestrator probe would be expensive;
    # this flag is an initialization-time control check, not continuous proof
    # that external IAM or bucket policy has not changed since startup.
    storage_ready = (
        isinstance(storage, S3QuarantineStorage)
        and getattr(storage, "_bucket_validated", False) is True
    )

    checks = {
        "database": database_ready,
        "distributed_rate_limit": rate_limit_ready,
        "distributed_token_revocation": revocation_ready,
        "private_quarantine_storage": storage_ready,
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

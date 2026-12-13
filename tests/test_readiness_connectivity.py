from contextlib import asynccontextmanager

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security.rate_limit import RedisSlidingWindowRateLimiter
from backend.app.security.token_revocation import RedisTokenRevocationStore
from backend.app.storage.aws_s3 import S3QuarantineSettings, S3QuarantineStorage


class _Cursor:
    async def fetchone(self):
        return (1,)


class _Connection:
    async def execute(self, statement: str):
        assert statement == "SELECT 1"
        return _Cursor()


class _Pool:
    closed = False

    def __init__(self, *, fail: bool = False):
        self.fail = fail
        self.probes = 0

    @asynccontextmanager
    async def connection(self, *, timeout: float):
        assert timeout == 1.0
        self.probes += 1
        if self.fail:
            raise RuntimeError("synthetic database diagnostic must not escape")
        yield _Connection()


class _Redis:
    def __init__(self, *, fail: bool = False):
        self.fail = fail
        self.probes = 0

    async def ping(self):
        self.probes += 1
        if self.fail:
            raise RuntimeError("synthetic Redis diagnostic must not escape")
        return True


def _storage(*, validated: bool = True) -> S3QuarantineStorage:
    adapter = S3QuarantineStorage(
        S3QuarantineSettings(
            bucket="finance-helper-test-bucket",
            region="ap-south-1",
            kms_key_id="arn:aws:kms:ap-south-1:000000000000:key/synthetic",
        ),
        client=object(),
    )
    adapter._bucket_validated = validated
    return adapter


def test_production_readiness_probes_live_database_and_redis(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    pool = _Pool()
    redis = _Redis()
    app.state.postgres_pool = pool
    app.state.rate_limiter = RedisSlidingWindowRateLimiter(redis, b"x" * 32)
    app.state.token_revocation_store = RedisTokenRevocationStore(redis)
    app.state.quarantine_storage = _storage()

    try:
        response = TestClient(app).get("/api/v1/ready")
    finally:
        app.state.postgres_pool = None
        app.state.rate_limiter = None
        app.state.token_revocation_store = None
        app.state.quarantine_storage = None

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "mode": "production",
        "checks": {
            "database": True,
            "distributed_rate_limit": True,
            "distributed_token_revocation": True,
            "private_quarantine_storage": True,
        },
    }
    assert pool.probes == 1
    # Both wrappers are independently checked even when they share one client.
    assert redis.probes == 2


def test_production_readiness_fails_closed_on_unreachable_dependencies(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    pool = _Pool(fail=True)
    redis = _Redis(fail=True)
    app.state.postgres_pool = pool
    app.state.rate_limiter = RedisSlidingWindowRateLimiter(redis, b"x" * 32)
    app.state.token_revocation_store = RedisTokenRevocationStore(redis)
    app.state.quarantine_storage = _storage(validated=False)

    try:
        response = TestClient(app).get("/api/v1/ready")
    finally:
        app.state.postgres_pool = None
        app.state.rate_limiter = None
        app.state.token_revocation_store = None
        app.state.quarantine_storage = None

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "mode": "production",
        "checks": {
            "database": False,
            "distributed_rate_limit": False,
            "distributed_token_revocation": False,
            "private_quarantine_storage": False,
        },
    }
    assert "synthetic database diagnostic" not in response.text
    assert "synthetic Redis diagnostic" not in response.text
    assert pool.probes == 1
    assert redis.probes == 2


def test_production_readiness_does_not_treat_closed_pool_as_ready(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    pool = _Pool()
    pool.closed = True
    app.state.postgres_pool = pool
    app.state.rate_limiter = None
    app.state.token_revocation_store = None
    app.state.quarantine_storage = None

    try:
        response = TestClient(app).get("/api/v1/ready")
    finally:
        app.state.postgres_pool = None
        app.state.rate_limiter = None
        app.state.token_revocation_store = None
        app.state.quarantine_storage = None

    assert response.status_code == 503
    assert response.json()["checks"]["database"] is False
    assert pool.probes == 0

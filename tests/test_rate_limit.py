import asyncio

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security.rate_limit import (
    InMemorySlidingWindowRateLimiter,
    RateLimitResult,
    client_fingerprint,
    validate_redis_url,
)


def test_in_memory_sliding_window_blocks_after_limit_and_expires():
    limiter = InMemorySlidingWindowRateLimiter()

    async def exercise():
        first = await limiter.check("auth", client_host="127.0.0.1", limit=2, window_seconds=60)
        second = await limiter.check("auth", client_host="127.0.0.1", limit=2, window_seconds=60)
        third = await limiter.check("auth", client_host="127.0.0.1", limit=2, window_seconds=60)
        other_client = await limiter.check("auth", client_host="127.0.0.2", limit=2, window_seconds=60)
        return first, second, third, other_client

    first, second, third, other_client = asyncio.run(exercise())
    assert first.allowed and second.allowed
    assert not third.allowed
    assert third.retry_after_seconds >= 1
    assert other_client.allowed


@pytest.mark.parametrize(
    "url",
    [
        "redis://redis.example.test:6379/0",
        "http://redis.example.test:6379/0",
        "rediss://redis.example.test:99999/0",
        "rediss://redis.example.test/0#fragment",
    ],
)
def test_production_redis_configuration_rejects_insecure_or_malformed_urls(url):
    with pytest.raises(ValueError):
        validate_redis_url(url, development=False)


def test_production_redis_requires_tls_and_authentication():
    assert validate_redis_url(
        "rediss://:synthetic-password@redis.example.test:6380/0",
        development=False,
    ).startswith("rediss://")
    with pytest.raises(ValueError):
        validate_redis_url("rediss://redis.example.test:6380/0", development=False)


def test_local_redis_is_development_only():
    assert validate_redis_url("redis://localhost:6379/0", development=True)
    with pytest.raises(ValueError):
        validate_redis_url("redis://localhost:6379/0", development=False)


def test_rate_limit_fingerprint_does_not_expose_client_address():
    digest = client_fingerprint("203.0.113.10", b"synthetic-secret-key-material-32-bytes")
    assert "203.0.113.10" not in digest
    assert len(digest) == 64


class AlwaysLimited:
    async def check(self, scope, *, client_host, limit, window_seconds):
        return RateLimitResult(False, 17)


class UnavailableLimiter:
    async def check(self, scope, *, client_host, limit, window_seconds):
        raise RuntimeError("private redis connection information")


def test_authentication_requests_are_rate_limited_with_retry_after(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    previous = app.state.rate_limiter
    app.state.rate_limiter = AlwaysLimited()
    try:
        response = TestClient(app).get("/api/v1/auth/session")
    finally:
        app.state.rate_limiter = previous

    assert response.status_code == 429
    assert response.headers["retry-after"] == "17"
    assert response.json() == {"detail": "Too many requests. Please try again later."}


def test_rate_limit_store_outage_fails_closed_without_leaking_details(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    previous = app.state.rate_limiter
    app.state.rate_limiter = UnavailableLimiter()
    try:
        response = TestClient(app).get("/api/v1/auth/session")
    finally:
        app.state.rate_limiter = previous

    assert response.status_code == 503
    assert response.json() == {"detail": "Rate-limit protection is temporarily unavailable."}
    assert "private redis" not in response.text


def test_production_never_accepts_the_in_memory_limiter(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    previous = app.state.rate_limiter
    app.state.rate_limiter = InMemorySlidingWindowRateLimiter()
    try:
        response = TestClient(app).get("/api/v1/auth/session")
    finally:
        app.state.rate_limiter = previous

    assert response.status_code == 503
    assert response.json() == {"detail": "Rate-limit protection is not configured."}


class RecordingLimiter:
    def __init__(self):
        self.calls = []

    async def check(self, scope, *, client_host, limit, window_seconds):
        self.calls.append((scope, client_host, limit, window_seconds))
        return RateLimitResult(False, 9)


def test_api_write_requests_are_rate_limited_before_route_execution(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    previous = app.state.rate_limiter
    limiter = RecordingLimiter()
    app.state.rate_limiter = limiter
    try:
        response = TestClient(app).post(
            "/api/v1/reconciliation/preview",
            content=b"{}",
            headers={"content-type": "application/json"},
        )
    finally:
        app.state.rate_limiter = previous

    assert response.status_code == 429
    assert response.headers["retry-after"] == "9"
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"detail": "Too many requests. Please try again later."}
    assert len(limiter.calls) == 1
    scope, _client_host, limit, window_seconds = limiter.calls[0]
    assert (scope, limit, window_seconds) == ("api-write", 120, 60)


def test_untrusted_forwarded_for_header_cannot_choose_rate_limit_identity(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    previous = app.state.rate_limiter
    limiter = RecordingLimiter()
    app.state.rate_limiter = limiter
    try:
        response = TestClient(app).get(
            "/api/v1/auth/session",
            headers={"X-Forwarded-For": "203.0.113.99"},
        )
    finally:
        app.state.rate_limiter = previous

    assert response.status_code == 429
    assert len(limiter.calls) == 1
    scope, client_host, limit, window_seconds = limiter.calls[0]
    assert scope == "authentication"
    assert client_host == "testclient"
    assert client_host != "203.0.113.99"
    assert (limit, window_seconds) == (30, 60)

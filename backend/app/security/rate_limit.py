"""Shared rate limiting for sensitive API routes.

Production uses Redis atomic sliding windows. The in-memory implementation is
strictly a local-development fallback and is never accepted in production.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from dataclasses import dataclass
import hashlib
import hmac
import os
import time
from urllib.parse import urlsplit
from uuid import uuid4

from redis.asyncio import Redis


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    retry_after_seconds: int = 0


def validate_redis_url(value: str, *, development: bool) -> str:
    raw = value.strip()
    try:
        parsed = urlsplit(raw)
        hostname = parsed.hostname
        parsed.port
    except ValueError:
        raise ValueError("Rate-limit store configuration is invalid.") from None
    if (
        parsed.scheme not in {"redis", "rediss"}
        or not hostname
        or parsed.fragment
        or parsed.query
    ):
        raise ValueError("Rate-limit store configuration is invalid.")
    local = hostname.lower() in {"localhost", "127.0.0.1", "::1"}
    if local and not development:
        raise ValueError("Local rate-limit stores are allowed only in development.")
    if not local and parsed.scheme != "rediss":
        raise ValueError("Remote rate-limit stores must use TLS.")
    if not development and not parsed.password:
        raise ValueError("Production rate-limit stores must require authentication.")
    return raw


def rate_limit_hmac_key() -> bytes:
    raw = os.getenv("FINANCE_HELPER_RATE_LIMIT_HMAC_KEY", "")
    development = os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() == "development"
    if development and not raw:
        return b"finance-helper-development-only-rate-limit-key"
    if len(raw.encode("utf-8")) < 32:
        raise ValueError("Rate-limit HMAC key must contain at least 32 bytes.")
    return raw.encode("utf-8")


def client_fingerprint(client_host: str, secret: bytes) -> str:
    # Never put raw IP addresses into Redis keys or rate-limit logs.
    return hmac.new(secret, client_host.encode("utf-8"), hashlib.sha256).hexdigest()


class InMemorySlidingWindowRateLimiter:
    """Single-process limiter for development/tests only."""

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check(self, scope: str, *, client_host: str, limit: int, window_seconds: int) -> RateLimitResult:
        key = f"{scope}:{client_host}"
        now = time.monotonic()
        cutoff = now - window_seconds
        async with self._lock:
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry = max(1, int(events[0] + window_seconds - now + 0.999))
                return RateLimitResult(False, retry)
            events.append(now)
            return RateLimitResult(True)


class RedisSlidingWindowRateLimiter:
    """Atomic cross-worker sliding-window limiter backed by Redis."""

    _SCRIPT = """
local now_parts = redis.call('TIME')
local now_ms = (tonumber(now_parts[1]) * 1000) + math.floor(tonumber(now_parts[2]) / 1000)
local window_ms = tonumber(ARGV[1])
local cutoff = now_ms - window_ms
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', cutoff)
local count = redis.call('ZCARD', KEYS[1])
local limit = tonumber(ARGV[2])
if count >= limit then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  local retry_ms = tonumber(oldest[2]) + window_ms - now_ms
  return {0, math.max(1, math.ceil(retry_ms / 1000))}
end
redis.call('ZADD', KEYS[1], now_ms, ARGV[3])
redis.call('PEXPIRE', KEYS[1], window_ms)
return {1, 0}
"""

    def __init__(self, redis: Redis, secret: bytes) -> None:
        self._redis = redis
        self._secret = secret

    async def check(self, scope: str, *, client_host: str, limit: int, window_seconds: int) -> RateLimitResult:
        fingerprint = client_fingerprint(client_host, self._secret)
        key = f"finance-helper:ratelimit:{scope}:{fingerprint}"
        result = await self._redis.eval(
            self._SCRIPT,
            1,
            key,
            window_seconds * 1000,
            limit,
            f"{time.time_ns()}:{uuid4().hex}",
        )
        return RateLimitResult(bool(int(result[0])), int(result[1]))


def create_development_limiter() -> InMemorySlidingWindowRateLimiter:
    if os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() != "development":
        raise RuntimeError("The in-memory rate limiter is restricted to development.")
    return InMemorySlidingWindowRateLimiter()

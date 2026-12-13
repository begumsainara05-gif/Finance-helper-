import asyncio
import os
from uuid import uuid4

import pytest

from redis.asyncio import Redis

from backend.app.security.rate_limit import RedisSlidingWindowRateLimiter, client_fingerprint
from backend.app.security.token_revocation import RedisTokenRevocationStore

pytestmark = pytest.mark.skipif(
    not os.getenv("FINANCE_HELPER_REDIS_URL"),
    reason="Redis integration service is available only in the dedicated CI integration job.",
)


def test_redis_sliding_window_is_shared_between_limiter_instances():
    async def exercise():
        url = os.environ["FINANCE_HELPER_REDIS_URL"]
        secret = b"synthetic-integration-secret-material-32-bytes"
        scope = f"integration-{uuid4().hex}"
        client_host = "198.51.100.23"
        redis = Redis.from_url(url, decode_responses=True)
        limiter_a = RedisSlidingWindowRateLimiter(redis, secret)
        limiter_b = RedisSlidingWindowRateLimiter(redis, secret)
        key = f"finance-helper:ratelimit:{scope}:{client_fingerprint(client_host, secret)}"
        try:
            assert await redis.ping()
            first = await limiter_a.check(scope, client_host=client_host, limit=2, window_seconds=60)
            second = await limiter_b.check(scope, client_host=client_host, limit=2, window_seconds=60)
            blocked = await limiter_a.check(scope, client_host=client_host, limit=2, window_seconds=60)
            separate_client = await limiter_b.check(
                scope, client_host="198.51.100.24", limit=2, window_seconds=60
            )
            assert first.allowed
            assert second.allowed
            assert not blocked.allowed
            assert blocked.retry_after_seconds >= 1
            assert separate_client.allowed
        finally:
            await redis.delete(key)
            await redis.aclose()

    asyncio.run(exercise())

def test_redis_token_revocation_is_shared_between_store_instances():
    async def exercise():
        url = os.environ["FINANCE_HELPER_REDIS_URL"]
        redis = Redis.from_url(url, decode_responses=True)
        store_a = RedisTokenRevocationStore(redis)
        store_b = RedisTokenRevocationStore(redis)
        fingerprint = uuid4().hex
        key = f"finance-helper:revoked-access-token:{fingerprint}"
        try:
            assert not await store_a.is_revoked(fingerprint)
            await store_a.revoke(fingerprint, ttl_seconds=60)
            assert await store_b.is_revoked(fingerprint)
        finally:
            await redis.delete(key)
            await redis.aclose()

    asyncio.run(exercise())

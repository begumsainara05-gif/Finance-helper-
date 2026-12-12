"""Provider-neutral access-token revocation stores.

Only a SHA-256 token fingerprint is persisted. Raw bearer credentials are never
stored. Production requires the shared Redis-backed store.
"""
from __future__ import annotations

import asyncio
import time

from redis.asyncio import Redis


class InMemoryTokenRevocationStore:
    """Development-only revocation store; not shared across workers or restarts."""

    def __init__(self) -> None:
        self._revoked: dict[str, float] = {}
        self._lock = asyncio.Lock()

    async def revoke(self, fingerprint: str, *, ttl_seconds: int) -> None:
        async with self._lock:
            self._revoked[fingerprint] = time.monotonic() + max(1, ttl_seconds)

    async def is_revoked(self, fingerprint: str) -> bool:
        async with self._lock:
            expires_at = self._revoked.get(fingerprint)
            if expires_at is None:
                return False
            if expires_at <= time.monotonic():
                self._revoked.pop(fingerprint, None)
                return False
            return True


class RedisTokenRevocationStore:
    """Shared revocation state for every API worker."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    @staticmethod
    def _key(fingerprint: str) -> str:
        return f"finance-helper:revoked-access-token:{fingerprint}"

    async def revoke(self, fingerprint: str, *, ttl_seconds: int) -> None:
        await self._redis.set(self._key(fingerprint), "1", ex=max(1, ttl_seconds))

    async def is_revoked(self, fingerprint: str) -> bool:
        return bool(await self._redis.exists(self._key(fingerprint)))

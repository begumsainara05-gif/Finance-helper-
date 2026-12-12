"""Explicit PostgreSQL pool and transaction-scoped tenant context.

This is infrastructure only. It is deliberately not wired into application startup
or any route until verified identity -> internal user mapping -> active membership
and provider-specific database roles are implemented and integration-tested.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from os import getenv
from typing import AsyncIterator
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool


class DatabaseConfigurationError(ValueError):
    """Raised when database configuration is absent or unsafe."""


@dataclass(frozen=True)
class PostgresSettings:
    conninfo: str = field(repr=False)
    min_size: int = 1
    max_size: int = 5
    timeout: float = 5.0

    @classmethod
    def from_env(cls) -> "PostgresSettings":
        """Read an explicit Finance Helper DSN without logging or exposing it."""
        conninfo = getenv("FINANCE_HELPER_DATABASE_URL", "").strip()
        environment = getenv("FINANCE_HELPER_ENV", "production").strip().lower()
        if not conninfo:
            raise DatabaseConfigurationError(
                "Database is not configured; set FINANCE_HELPER_DATABASE_URL explicitly."
            )

        try:
            parsed = urlsplit(conninfo)
            query = parse_qs(parsed.query)
            sslmode = query.get("sslmode", [""])[-1].lower()
            port = parsed.port
        except ValueError as exc:
            raise DatabaseConfigurationError("Database configuration is invalid.") from exc

        if parsed.scheme not in {"postgres", "postgresql"}:
            raise DatabaseConfigurationError("Database URL must use PostgreSQL.")
        if not parsed.hostname or not parsed.username or parsed.password is None:
            raise DatabaseConfigurationError("Database URL must include a host and credentials.")
        if parsed.fragment:
            raise DatabaseConfigurationError("Database URL fragments are not allowed.")

        local_hosts = {"localhost", "127.0.0.1", "::1"}
        is_local = parsed.hostname.lower() in local_hosts
        if is_local and environment != "development":
            raise DatabaseConfigurationError(
                "Local database connections are allowed only in explicit development mode."
            )
        if not is_local and sslmode not in {"require", "verify-ca", "verify-full"}:
            raise DatabaseConfigurationError(
                "Remote PostgreSQL connections must explicitly require TLS."
            )
        if is_local and sslmode == "disable" and environment != "development":
            raise DatabaseConfigurationError("Unencrypted database connections are not allowed.")

        min_size = _positive_int("FINANCE_HELPER_DB_POOL_MIN_SIZE", 1, maximum=10)
        max_size = _positive_int("FINANCE_HELPER_DB_POOL_MAX_SIZE", 5, maximum=20)
        timeout = _positive_float("FINANCE_HELPER_DB_POOL_TIMEOUT_SECONDS", 5.0, maximum=30.0)
        if min_size > max_size:
            raise DatabaseConfigurationError("Database pool minimum cannot exceed its maximum.")
        return cls(conninfo=conninfo, min_size=min_size, max_size=max_size, timeout=timeout)


def _positive_int(name: str, default: int, *, maximum: int) -> int:
    raw = getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise DatabaseConfigurationError(f"{name} must be an integer.") from exc
    if value < 1 or value > maximum:
        raise DatabaseConfigurationError(f"{name} must be between 1 and {maximum}.")
    return value


def _positive_float(name: str, default: float, *, maximum: float) -> float:
    raw = getenv(name, str(default)).strip()
    try:
        value = float(raw)
    except ValueError as exc:
        raise DatabaseConfigurationError(f"{name} must be a number.") from exc
    if not 0 < value <= maximum:
        raise DatabaseConfigurationError(f"{name} must be greater than 0 and at most {maximum}.")
    return value


async def open_postgres_pool(settings: PostgresSettings | None = None) -> AsyncConnectionPool:
    """Open a bounded async pool only when an explicit caller requests it.

    Supabase's transaction-mode pooler uses PgBouncer transaction pooling. Disable
    psycopg's automatic server-side prepared statements so repeated queries remain
    compatible with that mode. This does not change SQL parameterization or safety.

    This function does not create a database, run migrations, or select a provider.
    The caller owns the returned pool and must close it during application shutdown.
    """
    selected = settings or PostgresSettings.from_env()
    pool = AsyncConnectionPool(
        conninfo=selected.conninfo,
        min_size=selected.min_size,
        max_size=selected.max_size,
        timeout=selected.timeout,
        max_lifetime=1800,
        max_idle=300,
        open=False,
        kwargs={
            "application_name": "finance-helper-api",
            "prepare_threshold": None,
        },
    )
    try:
        await pool.open(wait=True)
    except BaseException:
        # A failed or cancelled startup must not leave background pool workers.
        try:
            await pool.close()
        except BaseException:
            # Preserve the original startup/cancellation exception.
            pass
        raise
    return pool


def _canonical_uuid(value: str, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a UUID string derived by the server.")
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(f"{field} must be a valid UUID.") from exc


@asynccontextmanager
async def tenant_transaction(
    pool: AsyncConnectionPool,
    *,
    internal_user_id: str,
    organization_id: str,
) -> AsyncIterator[AsyncConnection]:
    """Yield a transaction with transaction-local RLS context.

    The caller MUST supply IDs resolved by trusted server-side code after token
    verification and a fresh active-membership/permission check. Never pass IDs
    directly from request JSON, query parameters, headers or unverified claims.
    The database transaction-local settings are cleared automatically at commit
    or rollback, preventing pooled-connection context from leaking to another user.
    """
    user_id = _canonical_uuid(internal_user_id, "internal_user_id")
    org_id = _canonical_uuid(organization_id, "organization_id")
    async with pool.connection() as connection:
        async with connection.transaction():
            await connection.execute(
                "SELECT set_config('app.current_user_id', %s, true), "
                "set_config('app.current_organization_id', %s, true)",
                (user_id, org_id),
            )
            yield connection

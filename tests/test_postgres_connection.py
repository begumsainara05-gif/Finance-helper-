import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest

from backend.app.db.postgres import (
    DatabaseConfigurationError,
    PostgresSettings,
    tenant_transaction,
)


def set_remote_database(monkeypatch, url="postgresql://finance:secret@db.example.test:5432/finance?sslmode=require"):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    monkeypatch.setenv("FINANCE_HELPER_DATABASE_URL", url)
    monkeypatch.delenv("FINANCE_HELPER_DB_POOL_MIN_SIZE", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_DB_POOL_MAX_SIZE", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_DB_POOL_TIMEOUT_SECONDS", raising=False)


def test_database_settings_fail_closed_when_dsn_missing(monkeypatch):
    monkeypatch.delenv("FINANCE_HELPER_DATABASE_URL", raising=False)
    with pytest.raises(DatabaseConfigurationError, match="not configured"):
        PostgresSettings.from_env()


def test_database_settings_accept_remote_tls_dsn_without_exposing_secret(monkeypatch):
    set_remote_database(monkeypatch)
    settings = PostgresSettings.from_env()
    assert settings.min_size == 1
    assert settings.max_size == 5
    assert settings.timeout == 5.0
    assert "secret" not in repr(settings)


@pytest.mark.parametrize(
    "url",
    [
        "mysql://finance:secret@db.example.test/finance?sslmode=require",
        "postgresql://finance:secret@db.example.test/finance",
        "postgresql://finance:secret@db.example.test/finance?sslmode=disable",
        "postgresql://finance@db.example.test/finance?sslmode=require",
        "postgresql://finance:secret@db.example.test/finance?sslmode=require#fragment",
    ],
)
def test_database_settings_reject_unsupported_or_unsafe_urls(monkeypatch, url):
    set_remote_database(monkeypatch, url)
    with pytest.raises(DatabaseConfigurationError):
        PostgresSettings.from_env()


def test_local_database_requires_explicit_development_mode(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    monkeypatch.setenv(
        "FINANCE_HELPER_DATABASE_URL",
        "postgresql://finance:secret@localhost:5432/finance?sslmode=disable",
    )
    with pytest.raises(DatabaseConfigurationError, match="development mode"):
        PostgresSettings.from_env()


def test_pool_bounds_are_validated(monkeypatch):
    set_remote_database(monkeypatch)
    monkeypatch.setenv("FINANCE_HELPER_DB_POOL_MIN_SIZE", "6")
    monkeypatch.setenv("FINANCE_HELPER_DB_POOL_MAX_SIZE", "5")
    with pytest.raises(DatabaseConfigurationError, match="minimum cannot exceed"):
        PostgresSettings.from_env()


class FakeConnection:
    def __init__(self):
        self.execute = AsyncMock()
        self.transaction_calls = 0

    @asynccontextmanager
    async def transaction(self):
        self.transaction_calls += 1
        yield self


class FakePool:
    def __init__(self, connection):
        self._connection = connection

    @asynccontextmanager
    async def connection(self):
        yield self._connection


def test_tenant_context_is_set_transaction_locally_with_parameters():
    async def scenario():
        connection = FakeConnection()
        pool = FakePool(connection)
        async with tenant_transaction(
            pool,
            internal_user_id="11111111-1111-4111-8111-111111111111",
            organization_id="22222222-2222-4222-8222-222222222222",
        ) as yielded:
            assert yielded is connection
        connection.execute.assert_awaited_once_with(
            "SELECT set_config('app.current_user_id', %s, true), "
            "set_config('app.current_organization_id', %s, true)",
            ("11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"),
        )
        assert connection.transaction_calls == 1

    asyncio.run(scenario())


def test_tenant_context_rejects_non_uuid_before_acquiring_connection():
    async def scenario():
        connection = FakeConnection()
        pool = FakePool(connection)
        with pytest.raises(ValueError, match="valid UUID"):
            async with tenant_transaction(
                pool,
                internal_user_id="untrusted-user",
                organization_id="22222222-2222-4222-8222-222222222222",
            ):
                pass
        connection.execute.assert_not_awaited()

    asyncio.run(scenario())


def test_pool_startup_failure_closes_pool_workers(monkeypatch):
    from backend.app.db import postgres

    class BrokenPool:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.open = AsyncMock(side_effect=RuntimeError("synthetic connection failure"))
            self.close = AsyncMock()

    pool_holder = {}

    def build_pool(**kwargs):
        pool = BrokenPool(**kwargs)
        pool_holder["pool"] = pool
        return pool

    monkeypatch.setattr(postgres, "AsyncConnectionPool", build_pool)

    async def scenario():
        settings = PostgresSettings(
            conninfo="postgresql://synthetic:synthetic@db.example.test/finance?sslmode=require"
        )
        with pytest.raises(RuntimeError, match="synthetic connection failure"):
            await postgres.open_postgres_pool(settings)
        pool = pool_holder["pool"]
        pool.open.assert_awaited_once_with(wait=True)
        pool.close.assert_awaited_once_with()
        assert pool.kwargs["kwargs"]["prepare_threshold"] is None
        assert pool.kwargs["kwargs"]["application_name"] == "finance-helper-api"

    asyncio.run(scenario())

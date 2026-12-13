from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from backend.app import main


class FakePool:
    def __init__(self):
        self.close = AsyncMock()


def test_app_starts_without_database_configuration_and_keeps_pool_unavailable(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    monkeypatch.delenv("FINANCE_HELPER_DATABASE_URL", raising=False)
    opener = AsyncMock(side_effect=AssertionError("pool must not open without an explicit DSN"))
    monkeypatch.setattr(main, "open_postgres_pool", opener)

    with TestClient(main.app):
        assert main.app.state.postgres_pool is None

    opener.assert_not_awaited()
    assert main.app.state.postgres_pool is None


def test_development_app_opens_explicit_pool_and_closes_it_on_shutdown(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    monkeypatch.setenv(
        "FINANCE_HELPER_DATABASE_URL",
        "postgresql://synthetic:synthetic@db.example.test/finance?sslmode=require",
    )
    pool = FakePool()
    opener = AsyncMock(return_value=pool)
    monkeypatch.setattr(main, "open_postgres_pool", opener)

    with TestClient(main.app):
        opener.assert_awaited_once_with()
        assert main.app.state.postgres_pool is pool

    pool.close.assert_awaited_once_with()
    assert main.app.state.postgres_pool is None


@pytest.mark.parametrize("environment", ["production", "staging", "test", ""])
def test_non_development_app_never_opens_poc_database_even_if_dsn_is_present(
    monkeypatch, environment
):
    monkeypatch.setenv("FINANCE_HELPER_ENV", environment)
    monkeypatch.setenv(
        "FINANCE_HELPER_DATABASE_URL",
        "postgresql://synthetic:synthetic@db.example.test/finance?sslmode=require",
    )
    opener = AsyncMock(
        side_effect=AssertionError("the development POC database must never open outside development")
    )
    monkeypatch.setattr(main, "open_postgres_pool", opener)

    with TestClient(main.app):
        assert main.app.state.postgres_pool is None

    opener.assert_not_awaited()
    assert main.app.state.postgres_pool is None


def test_app_aborts_development_startup_without_leaking_database_driver_error(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    monkeypatch.setenv(
        "FINANCE_HELPER_DATABASE_URL",
        "postgresql://synthetic:synthetic@db.example.test/finance?sslmode=require",
    )
    opener = AsyncMock(side_effect=RuntimeError("secret DSN and driver internals"))
    monkeypatch.setattr(main, "open_postgres_pool", opener)

    with pytest.raises(RuntimeError, match="Database pool initialization failed") as raised:
        with TestClient(main.app):
            pass

    assert "secret DSN" not in str(raised.value)
    assert raised.value.__cause__ is None
    opener.assert_awaited_once_with()

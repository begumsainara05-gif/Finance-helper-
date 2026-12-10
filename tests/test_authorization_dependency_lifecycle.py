"""Lifecycle regression tests for the FastAPI tenant authorization dependency.

All identities, organizations and transaction contexts are synthetic. These tests
exercise dependency cleanup semantics without opening a database connection.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from psycopg_pool import AsyncConnectionPool
from starlette.requests import Request

import backend.app.auth.dependencies as dependencies
from backend.app.auth.authorization import AuthorizedTenantContext
from backend.app.auth.dependencies import require_authorized_tenant
from backend.app.auth.models import VerifiedIdentity

IDENTITY = VerifiedIdentity(
    subject="lifecycle-synthetic-subject",
    issuer="https://lifecycle.example.test/",
)
ORG_ID = "61000000-0000-4000-8000-000000000001"


def make_request(pool: AsyncConnectionPool) -> Request:
    app = FastAPI()
    app.state.postgres_pool = pool
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/synthetic-lifecycle-test",
        "raw_path": b"/synthetic-lifecycle-test",
        "query_string": b"",
        "headers": [],
        "client": ("testclient", 50001),
        "server": ("testserver", 80),
        "app": app,
    }
    return Request(scope)


class TrackingTransaction:
    def __init__(self):
        self.exit_calls = []
        self.context = AuthorizedTenantContext(
            internal_user_id="62000000-0000-4000-8000-000000000001",
            organization_id=ORG_ID,
            role="owner",
            connection=None,  # No database operation is performed in these unit tests.
        )

    async def __aenter__(self):
        return self.context

    async def __aexit__(self, exc_type, exc, traceback):
        self.exit_calls.append((exc_type, exc, traceback))
        return False


@pytest.fixture
def transaction(monkeypatch):
    tracked = TrackingTransaction()

    def build_transaction(*args, **kwargs):
        assert kwargs["identity"] == IDENTITY
        assert kwargs["organization_id"] == ORG_ID
        assert kwargs["required_permission"] == "clients.read"
        return tracked

    monkeypatch.setattr(
        dependencies,
        "authorized_tenant_transaction",
        build_transaction,
    )
    return tracked


@pytest.fixture
def unopened_pool():
    pool = AsyncConnectionPool(
        conninfo="postgresql://synthetic:synthetic@localhost/synthetic",
        open=False,
    )
    yield pool
    asyncio.run(pool.close())


def build_dependency(pool):
    return require_authorized_tenant("clients.read")(
        request=make_request(pool),
        organization_id=ORG_ID,
        identity=IDENTITY,
    )


def test_normal_dependency_completion_commits_transaction(unopened_pool, transaction):
    async def scenario():
        generated = build_dependency(unopened_pool)
        yielded = await anext(generated)
        assert yielded is transaction.context

        with pytest.raises(StopAsyncIteration):
            await anext(generated)

        assert len(transaction.exit_calls) == 1
        exc_type, exc, traceback = transaction.exit_calls[0]
        assert exc_type is None
        assert exc is None
        assert traceback is None

    asyncio.run(scenario())


def test_normal_generator_close_completes_transaction(unopened_pool, transaction):
    async def scenario():
        generated = build_dependency(unopened_pool)
        yielded = await anext(generated)
        assert yielded is transaction.context

        await generated.aclose()

        assert len(transaction.exit_calls) == 1
        assert transaction.exit_calls[0] == (None, None, None)

    asyncio.run(scenario())


def test_endpoint_exception_is_forwarded_to_transaction_rollback(unopened_pool, transaction):
    async def scenario():
        generated = build_dependency(unopened_pool)
        await anext(generated)
        failure = RuntimeError("synthetic endpoint failure")

        with pytest.raises(RuntimeError, match="synthetic endpoint failure"):
            await generated.athrow(failure)

        assert len(transaction.exit_calls) == 1
        exc_type, exc, traceback = transaction.exit_calls[0]
        assert exc_type is RuntimeError
        assert exc is failure
        assert traceback is not None

    asyncio.run(scenario())


def test_task_cancellation_is_forwarded_to_transaction_cleanup(unopened_pool, transaction):
    async def scenario():
        generated = build_dependency(unopened_pool)
        await anext(generated)
        cancellation = asyncio.CancelledError()

        with pytest.raises(asyncio.CancelledError):
            await generated.athrow(cancellation)

        assert len(transaction.exit_calls) == 1
        exc_type, exc, traceback = transaction.exit_calls[0]
        assert exc_type is asyncio.CancelledError
        assert exc is cancellation
        assert traceback is not None

    asyncio.run(scenario())

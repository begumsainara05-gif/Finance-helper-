"""Unit tests for the FastAPI tenant authorization dependency."""
import asyncio

import pytest
from fastapi import FastAPI, HTTPException
from psycopg import OperationalError
from psycopg_pool import AsyncConnectionPool, PoolClosed, PoolTimeout, TooManyRequests
from starlette.requests import Request

from backend.app.auth.authorization import (
    ActiveMembershipRequiredError,
    IdentityNotMappedError,
    PermissionDeniedError,
)
from backend.app.auth.dependencies import require_authorized_tenant
from backend.app.auth.models import VerifiedIdentity

IDENTITY = VerifiedIdentity(
    subject="synthetic-subject",
    issuer="https://identity.example.test/",
)
ORG_ID = "51000000-0000-4000-8000-000000000001"


def make_request(*, pool=None) -> Request:
    app = FastAPI()
    if pool is not None:
        app.state.postgres_pool = pool
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/synthetic-protected-test",
        "raw_path": b"/synthetic-protected-test",
        "query_string": b"",
        "headers": [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
        "app": app,
    }
    return Request(scope)


def test_permission_must_be_a_server_supported_constant():
    with pytest.raises(ValueError, match="supported server permission"):
        require_authorized_tenant("permission.from.request")


def test_dependency_fails_closed_when_database_pool_is_missing():
    async def scenario():
        dependency = require_authorized_tenant("clients.read")
        generated = dependency(
            request=make_request(),
            organization_id=ORG_ID,
            identity=IDENTITY,
        )
        with pytest.raises(HTTPException) as raised:
            await anext(generated)
        assert raised.value.status_code == 503
        assert raised.value.detail == "Tenant data access is not configured."

    asyncio.run(scenario())


def test_invalid_organization_id_is_rejected_before_pool_acquisition():
    async def scenario():
        pool = AsyncConnectionPool(
            conninfo="postgresql://synthetic:synthetic@localhost/synthetic",
            open=False,
        )
        try:
            dependency = require_authorized_tenant("clients.read")
            generated = dependency(
                request=make_request(pool=pool),
                organization_id="not-a-uuid",
                identity=IDENTITY,
            )
            with pytest.raises(HTTPException) as raised:
                await anext(generated)
            assert raised.value.status_code == 400
            assert raised.value.detail == "The organization selection is invalid."
        finally:
            await pool.close()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "database_error",
    [
        pytest.param(OperationalError("synthetic connection detail"), id="driver-error"),
        pytest.param(PoolTimeout("synthetic pool detail"), id="pool-timeout"),
        pytest.param(PoolClosed("synthetic pool closed detail"), id="pool-closed"),
        pytest.param(TooManyRequests("synthetic pool overloaded detail"), id="pool-overloaded"),
    ],
)
def test_database_acquisition_failures_are_sanitized_as_service_unavailable(
    monkeypatch, database_error
):
    from contextlib import asynccontextmanager

    import backend.app.auth.dependencies as dependencies

    @asynccontextmanager
    async def fail_before_authorization(*args, **kwargs):
        raise database_error
        yield  # pragma: no cover

    monkeypatch.setattr(
        dependencies,
        "authorized_tenant_transaction",
        fail_before_authorization,
    )

    async def scenario():
        pool = AsyncConnectionPool(
            conninfo="postgresql://synthetic:synthetic@localhost/synthetic",
            open=False,
        )
        try:
            dependency = require_authorized_tenant("clients.read")
            generated = dependency(
                request=make_request(pool=pool),
                organization_id=ORG_ID,
                identity=IDENTITY,
            )
            with pytest.raises(HTTPException) as raised:
                await anext(generated)

            assert raised.value.status_code == 503
            assert raised.value.detail == "Tenant data access is temporarily unavailable."
            assert "synthetic" not in raised.value.detail
        finally:
            await pool.close()

    asyncio.run(scenario())



@pytest.mark.parametrize(
    "authorization_error",
    [
        pytest.param(IdentityNotMappedError("synthetic identity detail"), id="identity-not-mapped"),
        pytest.param(ActiveMembershipRequiredError("synthetic membership detail"), id="membership-inactive"),
        pytest.param(PermissionDeniedError("synthetic permission detail"), id="permission-denied"),
    ],
)
def test_authorization_failures_are_sanitized_as_forbidden(
    monkeypatch, authorization_error
):
    from contextlib import asynccontextmanager

    import backend.app.auth.dependencies as dependencies

    @asynccontextmanager
    async def fail_authorization(*args, **kwargs):
        raise authorization_error
        yield  # pragma: no cover

    monkeypatch.setattr(
        dependencies,
        "authorized_tenant_transaction",
        fail_authorization,
    )

    async def scenario():
        pool = AsyncConnectionPool(
            conninfo="postgresql://synthetic:synthetic@localhost/synthetic",
            open=False,
        )
        try:
            generated = require_authorized_tenant("clients.read")(
                request=make_request(pool=pool),
                organization_id=ORG_ID,
                identity=IDENTITY,
            )
            with pytest.raises(HTTPException) as raised:
                await anext(generated)

            assert raised.value.status_code == 403
            assert raised.value.detail == "Organization access is not authorized."
            assert "synthetic" not in raised.value.detail
        finally:
            await pool.close()

    asyncio.run(scenario())

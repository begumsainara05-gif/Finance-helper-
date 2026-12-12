from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

from backend.app.api.routes.audit import router as audit_router
from backend.app.api.routes.clients import router as clients_router
from backend.app.api.routes.exceptions import router as exceptions_router
from backend.app.api.routes.imports import router as imports_router
from backend.app.api.routes.reconciliation import preview_import, preview_reconciliation
from backend.app.api.routes.reconciliation_runs import router as reconciliation_runs_router


TENANT_PERSISTENCE_ROUTERS = (
    clients_router,
    audit_router,
    exceptions_router,
    imports_router,
    reconciliation_runs_router,
)


def _dependency_tree_has_tenant_guard(dependant) -> bool:
    call = getattr(dependant, "call", None)
    if getattr(call, "required_permission", None):
        return True
    return any(
        _dependency_tree_has_tenant_guard(child)
        for child in getattr(dependant, "dependencies", ())
    )


def test_every_tenant_persistence_route_uses_central_authorization_dependency():
    routes = [
        route
        for router in TENANT_PERSISTENCE_ROUTERS
        for route in router.routes
        if isinstance(route, APIRoute)
    ]
    assert routes, "Expected tenant persistence routes to be registered."

    uncovered = [
        f"{','.join(sorted(route.methods or []))} {route.path}"
        for route in routes
        if not _dependency_tree_has_tenant_guard(route.dependant)
    ]
    assert not uncovered, (
        "Tenant persistence routes must use require_authorized_tenant: "
        + ", ".join(uncovered)
    )


class _RequestThatMustNotBeInspected:
    @property
    def headers(self):
        raise AssertionError("Request headers/body must not be inspected outside development.")


@pytest.mark.parametrize("environment", ["production", "staging", "", "test"])
@pytest.mark.parametrize("source_type", ["gstr2b", "purchase_register"])
def test_csv_preview_rejects_non_development_before_request_inspection(
    monkeypatch, environment, source_type
):
    monkeypatch.setenv("FINANCE_HELPER_ENV", environment)

    async def invoke():
        with pytest.raises(HTTPException) as raised:
            await preview_import(
                request=_RequestThatMustNotBeInspected(),
                source_type=source_type,
            )
        assert raised.value.status_code == 503
        assert raised.value.detail == (
            "Preview imports are disabled in production until security controls are implemented."
        )

    asyncio.run(invoke())


@pytest.mark.parametrize("environment", ["production", "staging", "", "test"])
def test_reconciliation_preview_rejects_non_development_before_request_inspection(
    monkeypatch, environment
):
    monkeypatch.setenv("FINANCE_HELPER_ENV", environment)

    async def invoke():
        with pytest.raises(HTTPException) as raised:
            await preview_reconciliation(request=_RequestThatMustNotBeInspected())
        assert raised.value.status_code == 503
        assert raised.value.detail == (
            "Preview imports are disabled in production until security controls are implemented."
        )

    asyncio.run(invoke())

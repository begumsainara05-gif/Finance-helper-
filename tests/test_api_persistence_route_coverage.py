from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

from backend.app.main import app
from backend.app.api.routes.reconciliation import preview_import, preview_reconciliation


TENANT_PERSISTENCE_PREFIXES = (
    "/api/v1/clients",
    "/api/v1/audit-events",
    "/api/v1/exceptions",
    "/api/v1/imports",
    "/api/v1/reconciliation/runs",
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
        for route in app.routes
        if isinstance(route, APIRoute)
        and any(route.path.startswith(prefix) for prefix in TENANT_PERSISTENCE_PREFIXES)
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

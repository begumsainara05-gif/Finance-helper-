"""Fail-closed inventory of every versioned API route and its server-side auth boundary."""
from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app.api.routes.audit import router as audit_router
from backend.app.api.routes.auth import router as auth_router
from backend.app.api.routes.clients import router as clients_router
from backend.app.api.routes.exceptions import router as exceptions_router
from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.imports import router as imports_router
from backend.app.api.routes.reconciliation import router as preview_router
from backend.app.api.routes.reconciliation_runs import router as runs_router
from backend.app.auth.dependencies import require_authorized_tenant
from backend.app.auth.identity import require_verified_identity
from backend.app.main import app

ROUTERS = (
    health_router,
    auth_router,
    audit_router,
    clients_router,
    exceptions_router,
    imports_router,
    runs_router,
    preview_router,
)


PROTECTED_PERMISSIONS = {
    ("/api/v1/clients", "GET"): "clients.read",
    ("/api/v1/clients", "POST"): "clients.manage",
    ("/api/v1/clients/{client_id}/archive", "POST"): "clients.manage",
    ("/api/v1/imports", "POST"): "imports.create",
    ("/api/v1/imports", "GET"): "reconciliation.read",
    ("/api/v1/imports/{job_id}", "GET"): "reconciliation.read",
    ("/api/v1/reconciliation/runs", "POST"): "reconciliation.run",
    ("/api/v1/reconciliation/runs", "GET"): "reconciliation.read",
    ("/api/v1/reconciliation/runs/{run_id}", "GET"): "reconciliation.read",
    ("/api/v1/exceptions", "GET"): "exceptions.read",
    ("/api/v1/exceptions/{case_id}/comments", "GET"): "exceptions.read",
    ("/api/v1/exceptions/{case_id}/assignments", "GET"): "exceptions.read",
    ("/api/v1/exceptions/{case_id}/comments", "POST"): "exceptions.review",
    ("/api/v1/exceptions/{case_id}/assign", "POST"): "exceptions.review",
    ("/api/v1/exceptions/{case_id}/assignments/{assignment_id}/revoke", "POST"): "exceptions.review",
    ("/api/v1/exceptions/{case_id}/status", "PATCH"): "exceptions.review",
    ("/api/v1/audit-events", "GET"): "audit.read",
}

VERIFIED_IDENTITY_ROUTES = {
    ("/api/v1/auth/session", "GET"),
    ("/api/v1/auth/logout", "POST"),
    ("/api/v1/auth/organizations", "GET"),
    ("/api/v1/auth/organizations/{organization_id}/members", "GET"),
}

INTENTIONALLY_PUBLIC_DEVELOPMENT_ROUTES = {
    ("/api/v1/health", "GET"),
    ("/api/v1/reconciliation/imports/preview", "POST"),
    ("/api/v1/reconciliation/preview", "POST"),
}


def _api_routes() -> dict[tuple[str, str], object]:
    result: dict[tuple[str, str], object] = {}
    for router in ROUTERS:
        for route in router.routes:
            path = f"/api/v1{route.path}"
            if not hasattr(route, "dependant"):
                continue
            for method in route.methods or set():
                if method in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                    result[(path, method)] = route
    return result

def _dependency_calls(route: object) -> Iterator[object]:
    def walk(dependant) -> Iterator[object]:
        for child in dependant.dependencies:
            yield child.call
            yield from walk(child)

    return walk(getattr(route, "dependant"))


def test_every_versioned_api_operation_is_in_the_explicit_route_inventory() -> None:
    expected = (
        set(PROTECTED_PERMISSIONS)
        | VERIFIED_IDENTITY_ROUTES
        | INTENTIONALLY_PUBLIC_DEVELOPMENT_ROUTES
    )
    assert set(_api_routes()) == expected
    openapi_operations = {
        (path, method.upper())
        for path, operations in app.openapi()["paths"].items()
        if path.startswith("/api/v1")
        for method in operations
    }
    assert openapi_operations == expected


def test_every_business_route_has_exactly_one_fixed_server_permission() -> None:
    routes = _api_routes()
    for operation, expected_permission in PROTECTED_PERMISSIONS.items():
        calls = list(_dependency_calls(routes[operation]))
        permissions = [
            getattr(call, "required_permission")
            for call in calls
            if getattr(call, "required_permission", None) is not None
        ]
        assert permissions == [expected_permission], operation
        assert require_verified_identity in calls, operation


def test_identity_routes_require_a_verified_access_token() -> None:
    routes = _api_routes()
    for operation in VERIFIED_IDENTITY_ROUTES:
        calls = list(_dependency_calls(routes[operation]))
        assert require_verified_identity in calls, operation
        assert not any(
            getattr(call, "required_permission", None) is not None
            for call in calls
        ), operation


def test_public_routes_are_only_health_and_development_preview_operations() -> None:
    routes = _api_routes()
    for operation in INTENTIONALLY_PUBLIC_DEVELOPMENT_ROUTES:
        calls = list(_dependency_calls(routes[operation]))
        assert require_verified_identity not in calls, operation
        assert not any(
            getattr(call, "required_permission", None) is not None
            for call in calls
        ), operation


def test_every_protected_route_uses_the_same_fail_closed_tenant_dependency() -> None:
    routes = _api_routes()
    expected_code = require_authorized_tenant("clients.read").__code__
    for operation in PROTECTED_PERMISSIONS:
        calls = list(_dependency_calls(routes[operation]))
        tenant_dependencies = [
            call for call in calls
            if getattr(call, "required_permission", None) is not None
        ]
        assert len(tenant_dependencies) == 1, operation
        assert tenant_dependencies[0].__code__ is expected_code, operation



PAGINATED_READ_ROUTES = (
    ("/api/v1/audit-events", "/api/v1/audit-events"),
    ("/api/v1/exceptions", "/api/v1/exceptions"),
    ("/api/v1/imports", "/api/v1/imports"),
    ("/api/v1/reconciliation/runs", "/api/v1/reconciliation/runs"),
    (
        "/api/v1/exceptions/75000000-0000-4000-8000-000000000001/assignments",
        "/api/v1/exceptions/{case_id}/assignments",
    ),
)


@pytest.mark.parametrize(("request_path", "route_path"), PAGINATED_READ_ROUTES)
@pytest.mark.parametrize(
    "query",
    (
        "limit=0",
        "limit=101",
        "offset=-1",
        "offset=10001",
    ),
)
def test_paginated_read_routes_reject_out_of_range_query_values(
    monkeypatch, request_path: str, route_path: str, query: str
) -> None:
    """Reject invalid pagination before any tenant data query is executed."""
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    route = next(
        item
        for item in app.routes
        if getattr(item, "path", None) == route_path
        and "GET" in (getattr(item, "methods", None) or set())
    )
    dependencies = list(_dependency_calls(route))
    tenant_dependency = next(
        call
        for call in dependencies
        if getattr(call, "required_permission", None) is not None
    )

    previous = app.dependency_overrides.get(tenant_dependency)
    app.dependency_overrides[tenant_dependency] = lambda: SimpleNamespace()
    try:
        response = TestClient(app).get(f"{request_path}?{query}")
    finally:
        if previous is None:
            app.dependency_overrides.pop(tenant_dependency, None)
        else:
            app.dependency_overrides[tenant_dependency] = previous

    assert response.status_code == 422
    assert response.json()["detail"]



@pytest.mark.parametrize(
    ("path", "query"),
    (
        ("/api/v1/audit-events", "event_type=bad%20event"),
        ("/api/v1/audit-events", "entity_type=unknown"),
        ("/api/v1/exceptions", "status=unknown"),
        ("/api/v1/exceptions", "client_id=not-a-uuid"),
        ("/api/v1/imports", "client_id=not-a-uuid"),
        ("/api/v1/reconciliation/runs", "client_id=not-a-uuid"),
    ),
)
def test_protected_read_routes_reject_malformed_filters(
    monkeypatch, path: str, query: str
) -> None:
    """Malformed filter values are rejected at the HTTP boundary."""
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    route = next(
        item
        for item in app.routes
        if getattr(item, "path", None) == path
        and "GET" in (getattr(item, "methods", None) or set())
    )
    tenant_dependency = next(
        call
        for call in _dependency_calls(route)
        if getattr(call, "required_permission", None) is not None
    )

    previous = app.dependency_overrides.get(tenant_dependency)
    app.dependency_overrides[tenant_dependency] = lambda: SimpleNamespace()
    try:
        response = TestClient(app).get(f"{path}?{query}")
    finally:
        if previous is None:
            app.dependency_overrides.pop(tenant_dependency, None)
        else:
            app.dependency_overrides[tenant_dependency] = previous

    assert response.status_code == 422
    assert response.json()["detail"]

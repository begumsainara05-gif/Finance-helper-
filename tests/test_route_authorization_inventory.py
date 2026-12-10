"""Fail-closed inventory of every versioned API route and its server-side auth boundary."""
from __future__ import annotations

from collections.abc import Iterator

from backend.app.auth.identity import require_verified_identity
from backend.app.main import app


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
    ("/api/v1/exceptions/{case_id}/comments", "POST"): "exceptions.review",
    ("/api/v1/exceptions/{case_id}/assign", "POST"): "exceptions.review",
    ("/api/v1/exceptions/{case_id}/status", "PATCH"): "exceptions.review",
    ("/api/v1/audit-events", "GET"): "audit.read",
}

VERIFIED_IDENTITY_ROUTES = {
    ("/api/v1/auth/session", "GET"),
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
    for route in app.routes:
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None)
        if not isinstance(path, str) or not path.startswith("/api/v1") or not hasattr(route, "dependant"):
            continue
        for method in methods or set():
            if method in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                result[(route.path, method)] = route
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

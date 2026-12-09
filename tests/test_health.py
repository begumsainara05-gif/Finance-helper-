from fastapi.testclient import TestClient
from starlette.middleware.cors import CORSMiddleware

from backend.app.main import app

client = TestClient(app)


def test_health_endpoint_reports_service_status() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "finance-helper-api",
    }


def test_api_docs_are_available() -> None:
    response = client.get("/api/docs")

    assert response.status_code == 200


def test_api_sets_baseline_security_and_no_store_headers() -> None:
    response = client.get("/api/v1/health")

    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_cors_uses_explicit_origins_without_browser_credentials() -> None:
    cors = next(middleware for middleware in app.user_middleware if middleware.cls is CORSMiddleware)

    assert "*" not in cors.kwargs["allow_origins"]
    assert cors.kwargs["allow_credentials"] is False

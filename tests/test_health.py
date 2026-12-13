import importlib

from fastapi.testclient import TestClient
from starlette.middleware.cors import CORSMiddleware

import backend.app.main as main_module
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



def test_readiness_reports_development_preview_without_claiming_production_readiness(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    response = client.get("/api/v1/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "mode": "development_preview",
        "checks": {"production_dependencies": "not_applicable"},
    }


def test_production_readiness_fails_closed_when_required_services_are_missing(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    monkeypatch.delenv("FINANCE_HELPER_DATABASE_URL", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_REDIS_URL", raising=False)
    production_app = importlib.reload(main_module).app
    production_client = TestClient(production_app)

    response = production_client.get("/api/v1/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "mode": "production",
        "checks": {
            "database": False,
            "distributed_rate_limit": False,
            "distributed_token_revocation": False,
            "private_quarantine_storage": False,
        },
    }
    assert "postgres" not in response.text.lower()
    assert "redis://" not in response.text.lower()
    assert "password" not in response.text.lower()


def test_liveness_remains_available_when_production_is_not_ready(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    production_app = importlib.reload(main_module).app
    production_client = TestClient(production_app)

    assert production_client.get("/api/v1/health").status_code == 200
    assert production_client.get("/api/v1/ready").status_code == 503

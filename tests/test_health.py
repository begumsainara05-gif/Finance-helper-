from fastapi.testclient import TestClient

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

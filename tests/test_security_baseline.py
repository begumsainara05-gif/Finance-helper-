from fastapi.testclient import TestClient

from backend.app.main import app


client = TestClient(app)


def test_baseline_security_headers_are_present_on_successful_responses() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["permissions-policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )


def test_baseline_security_headers_are_present_on_error_responses() -> None:
    response = client.get("/route-that-does-not-exist")

    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_interactive_api_documentation_is_not_exposed_in_default_environment() -> None:
    assert client.get("/api/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404

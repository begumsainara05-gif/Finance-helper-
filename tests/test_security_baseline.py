import importlib
import json
import logging
import re

import pytest

from fastapi.testclient import TestClient

import backend.app.main as main_module
from backend.app.main import app


client = TestClient(app)

CSV_HEADER = (
    "supplier_gstin,recipient_gstin,document_type,invoice_number,invoice_date,"
    "taxable_value,igst,cgst,sgst,cess\n"
)
VALID_ROW = (
    "18AABCA1234F1Z5,18AACCN5678G1Z2,invoice,INV-001,2026-11-01,"
    "1000.00,180.00,0.00,0.00,0.00\n"
)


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


def test_interactive_api_documentation_is_disabled_in_production(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    production_app = importlib.reload(main_module).app
    production_client = TestClient(production_app)

    assert production_client.get("/api/docs").status_code == 404
    assert production_client.get("/openapi.json").status_code == 404


def test_csv_preview_rejects_invalid_utf8() -> None:
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=b"\xff",
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "CSV must use UTF-8 encoding."


def test_csv_preview_rejects_null_bytes() -> None:
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(CSV_HEADER + VALID_ROW).encode() + b"\x00",
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "CSV contains invalid null characters."


def test_csv_preview_rejects_duplicate_headers() -> None:
    duplicate_header = CSV_HEADER.replace(
        "invoice_number,invoice_date",
        "invoice_number,invoice_number",
    )
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(duplicate_header + VALID_ROW).encode(),
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "CSV contains duplicate column names."


def test_csv_preview_reports_rows_with_extra_values() -> None:
    extra_value_row = VALID_ROW.rstrip("\n") + ",unexpected\n"
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(CSV_HEADER + extra_value_row).encode(),
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid_record_count"] == 0
    assert body["invalid_record_count"] == 1
    assert body["errors"][0]["row"] == 2
    assert body["errors"][0]["message"] == "Row contains more values than the header."


def test_csv_preview_rejects_malformed_quoted_csv() -> None:
    malformed = CSV_HEADER + '"18AABCA1234F1Z5,18AACCN5678G1Z2,invoice'
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=malformed.encode(),
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "CSV structure is malformed."


def test_cors_does_not_reflect_untrusted_origins() -> None:
    response = client.get(
        "/api/v1/health",
        headers={"origin": "https://untrusted.example"},
    )

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_cors_allows_configured_local_development_origin() -> None:
    response = client.get(
        "/api/v1/health",
        headers={"origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_preflight_only_allows_configured_origin_and_method() -> None:
    response = client.options(
        "/api/v1/reconciliation/preview",
        headers={
            "origin": "http://localhost:5173",
            "access-control-request-method": "POST",
            "access-control-request-headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "POST" in response.headers["access-control-allow-methods"]



def test_production_cors_defaults_to_deny_all_origins(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    monkeypatch.delenv("FINANCE_HELPER_CORS_ORIGINS", raising=False)
    production_app = importlib.reload(main_module).app
    cors = next(
        middleware
        for middleware in production_app.user_middleware
        if middleware.cls.__name__ == "CORSMiddleware"
    )

    assert cors.kwargs["allow_origins"] == []
    assert cors.kwargs["allow_credentials"] is False


def test_production_cors_accepts_only_exact_https_origins() -> None:
    assert main_module._parse_cors_origins(
        "https://app.example.test,https://admin.example.test/",
        development=False,
    ) == ["https://app.example.test", "https://admin.example.test"]


@pytest.mark.parametrize(
    "origin",
    [
        "http://app.example.test",
        "https://app.example.test/path",
        "https://app.example.test?tenant=1",
        "https://user:password@app.example.test",
        "https://app.example.test:99999",
        "https://*.example.test",
        "javascript://app.example.test",
    ],
)
def test_production_cors_rejects_non_exact_or_insecure_origins(origin: str) -> None:
    with pytest.raises(RuntimeError):
        main_module._parse_cors_origins(origin, development=False)


def test_local_http_cors_is_allowed_only_for_loopback_in_development() -> None:
    assert main_module._parse_cors_origins(
        "http://localhost:5173,http://127.0.0.1:5173,http://[::1]:5173",
        development=True,
    ) == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://[::1]:5173",
    ]
    with pytest.raises(RuntimeError):
        main_module._parse_cors_origins("http://app.example.test", development=True)
    with pytest.raises(RuntimeError):
        main_module._parse_cors_origins("http://localhost:5173", development=False)


def test_cors_origin_duplicates_are_normalized() -> None:
    assert main_module._parse_cors_origins(
        "https://app.example.test, https://app.example.test/",
        development=False,
    ) == ["https://app.example.test"]


def test_request_validation_errors_do_not_echo_submitted_values() -> None:
    secret_value = "SENSITIVE-TAXPAYER-INPUT-DO-NOT-ECHO"
    response = client.post(
        f"/api/v1/reconciliation/imports/preview?source_type={secret_value}",
        content=b"synthetic request body",
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Request validation failed."}
    assert secret_value not in response.text
    assert "synthetic request body" not in response.text
    assert '"input"' not in response.text
    assert '"ctx"' not in response.text


def test_csv_template_errors_do_not_echo_untrusted_header_names() -> None:
    sensitive_header = "sensitive-taxpayer-header-do-not-echo"
    header = CSV_HEADER.rstrip() + "," + sensitive_header + "\n"
    row = VALID_ROW.rstrip() + ",synthetic-value\n"
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(header + row).encode(),
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "CSV columns do not match the supported template."
    assert sensitive_header not in response.text
    assert "synthetic-value" not in response.text



def test_access_log_uses_route_template_and_redacts_query_and_authorization(caplog) -> None:
    caplog.set_level(logging.INFO, logger="finance_helper.access")
    sensitive_query = "synthetic-private-query-value"
    sensitive_bearer = "Bearer synthetic-private-access-token"
    response = client.get(
        f"/api/v1/health?access_token={sensitive_query}",
        headers={
            "authorization": sensitive_bearer,
            "x-request-id": "caller-controlled-request-id",
        },
    )

    request_id = response.headers["x-request-id"]
    assert re.fullmatch(r"[0-9a-f]{32}", request_id)
    assert request_id != "caller-controlled-request-id"
    records = [
        record.getMessage()
        for record in caplog.records
        if record.name == "finance_helper.access" and record.getMessage().startswith("api_request ")
    ]
    assert len(records) == 1
    event = json.loads(records[0].removeprefix("api_request "))
    assert event == {
        "duration_ms": event["duration_ms"],
        "event": "api_request",
        "method": "GET",
        "request_id": request_id,
        "route": "/health",
        "status_code": 200,
    }
    assert isinstance(event["duration_ms"], (int, float))
    assert event["duration_ms"] >= 0
    assert sensitive_query not in caplog.text
    assert sensitive_bearer not in caplog.text
    assert "access_token=" not in caplog.text

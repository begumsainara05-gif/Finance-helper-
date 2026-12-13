"""Synthetic CSV schema, malformed-row and safe-error regressions."""
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)
HEADERS = {"content-type": "text/csv"}
CSV_HEADER = (
    "supplier_gstin,recipient_gstin,document_type,invoice_number,invoice_date,"
    "taxable_value,igst,cgst,sgst,cess\n"
)
VALID_ROW = (
    "18AABCA1234F1Z5,18AACCN5678G1Z2,invoice,INV-CSV-1,2026-11-01,"
    "100.00,18.00,0.00,0.00,0.00\n"
)


def preview(content: bytes):
    return client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=content,
        headers=HEADERS,
    )


def test_csv_requires_all_template_columns_and_rejects_unknown_columns() -> None:
    missing = preview(b"supplier_gstin,invoice_number\n18AABCA1234F1Z5,INV-1\n")
    extra = preview((CSV_HEADER.rstrip("\n") + ",private_note\n" + VALID_ROW.rstrip("\n") + ",x\n").encode())

    assert missing.status_code == 422
    assert extra.status_code == 422
    assert missing.json()["detail"] == "CSV columns do not match the supported template."
    assert extra.json()["detail"] == "CSV columns do not match the supported template."


def test_csv_rejects_duplicate_headers_and_header_case_variants() -> None:
    duplicate = preview((CSV_HEADER.rstrip("\n") + ",invoice_number\n").encode())
    case_variant = preview(CSV_HEADER.replace("supplier_gstin", "Supplier_GSTIN").encode())

    assert duplicate.status_code == 422
    assert duplicate.json()["detail"] == "CSV contains duplicate column names."
    assert case_variant.status_code == 422


def test_short_rows_report_missing_values_without_echoing_source_data() -> None:
    short_row = "18AABCA1234F1Z5,18AACCN5678G1Z2,invoice,INV-PRIVATE,2026-11-01,100.00\n"
    response = preview((CSV_HEADER + short_row).encode())

    assert response.status_code == 200
    body = response.json()
    assert body["valid_record_count"] == 0
    assert body["invalid_record_count"] == 1
    assert "igst is required" in body["errors"][0]["message"]
    assert "INV-PRIVATE" not in body["errors"][0]["message"]


def test_long_rows_are_rejected_as_row_errors_without_persisting_partial_data() -> None:
    long_row = VALID_ROW.rstrip("\n") + ",unexpected-value\n"
    response = preview((CSV_HEADER + long_row).encode())

    assert response.status_code == 200
    body = response.json()
    assert body["valid_record_count"] == 0
    assert body["invalid_record_count"] == 1
    assert "more values than the header" in body["errors"][0]["message"]
    assert body["persisted"] is False


def test_malformed_quoted_csv_fails_closed_with_safe_error() -> None:
    response = preview((CSV_HEADER + '"unterminated,field\n').encode())

    assert response.status_code == 422
    assert response.json()["detail"] == "CSV structure is malformed."


def test_csv_money_precision_is_not_silently_rounded() -> None:
    response = preview((
        CSV_HEADER + VALID_ROW.replace("100.00", "100.005")
    ).encode())

    assert response.status_code == 200
    body = response.json()
    assert body["valid_record_count"] == 0
    assert body["invalid_record_count"] == 1
    assert "at most 2 decimal places" in body["errors"][0]["message"]


def test_csv_validation_error_list_is_bounded(monkeypatch) -> None:
    from backend.app.api.routes import reconciliation

    monkeypatch.setattr(reconciliation, "MAX_ROWS", 60)
    bad_rows = "".join(
        VALID_ROW.replace("INV-CSV-1", f"INV-BAD-{index}").replace("100.00", "-1.00")
        for index in range(55)
    )
    response = preview((CSV_HEADER + bad_rows).encode())

    assert response.status_code == 200
    body = response.json()
    assert body["invalid_record_count"] == 55
    assert len(body["errors"]) == 50
    assert body["errors_truncated"] is True

import asyncio
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.api.routes.reconciliation import _read_bounded_body

from backend.app.main import app

client = TestClient(app)

HEADERS = {
    "content-type": "text/csv",
}

CSV_HEADER = (
    "supplier_gstin,recipient_gstin,document_type,invoice_number,invoice_date,"
    "taxable_value,igst,cgst,sgst,cess\n"
)

VALID_ROW = (
    "18AABCA1234F1Z5,18AACCN5678G1Z2,invoice,INV-001,2026-11-01,"
    "1000.00,180.00,0.00,0.00,0.00\n"
)


def test_csv_preview_validates_and_does_not_persist() -> None:
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(CSV_HEADER + VALID_ROW).encode(),
        headers=HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source_type"] == "gstr2b"
    assert body["valid_record_count"] == 1
    assert body["invalid_record_count"] == 0
    assert body["persisted"] is False
    assert body["preview"][0]["invoice_number"] == "INV-001"
    assert len(body["file_sha256"]) == 64


def test_csv_preview_reports_invalid_rows_without_silently_accepting_them() -> None:
    bad_row = (
        "NOT-A-GSTIN,18AACCN5678G1Z2,invoice,INV-002,2026-11-01,"
        "1000.00,180.00,0.00,0.00,0.00\n"
    )
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=purchase_register",
        content=(CSV_HEADER + VALID_ROW + bad_row).encode(),
        headers=HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid_record_count"] == 1
    assert body["invalid_record_count"] == 1
    assert body["errors"][0]["row"] == 3
    assert "NOT-A-GSTIN" not in body["errors"][0]["message"]


def test_csv_preview_rejects_unexpected_columns() -> None:
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=b"invoice_number,unknown_column\nINV-1,x\n",
        headers=HEADERS,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "CSV columns do not match the supported template."


def test_csv_preview_rejects_wrong_content_type() -> None:
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=b"abc",
        headers={"content-type": "application/octet-stream"},
    )

    assert response.status_code == 415


def test_csv_preview_rejects_oversized_payload(monkeypatch) -> None:
    from backend.app.api.routes import reconciliation

    monkeypatch.setattr(reconciliation, "MAX_FILE_BYTES", 10)
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=b"x" * 11,
        headers=HEADERS,
    )

    assert response.status_code == 413


def test_preview_imports_are_disabled_in_production(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(CSV_HEADER + VALID_ROW).encode(),
        headers=HEADERS,
    )

    assert response.status_code == 503


def test_reconciliation_returns_exact_partial_and_missing_categories() -> None:
    gstr2b = [{
        "supplier_gstin": "18AABCA1234F1Z5",
        "recipient_gstin": "18AACCN5678G1Z2",
        "document_type": "invoice",
        "invoice_number": "INV-000",
        "invoice_date": "2026-10-31",
        "taxable_value": "250.00",
        "igst": "45.00",
        "cgst": "0.00",
        "sgst": "0.00",
        "cess": "0.00",
        "source_row": 1,
    }, {
        "supplier_gstin": "18AABCA1234F1Z5",
        "recipient_gstin": "18AACCN5678G1Z2",
        "document_type": "invoice",
        "invoice_number": "INV-001",
        "invoice_date": "2026-11-01",
        "taxable_value": "1000.00",
        "igst": "180.00",
        "cgst": "0.00",
        "sgst": "0.00",
        "cess": "0.00",
        "source_row": 2,
    }, {
        "supplier_gstin": "18AABCA1234F1Z5",
        "recipient_gstin": "18AACCN5678G1Z2",
        "document_type": "invoice",
        "invoice_number": "INV-002",
        "invoice_date": "2026-11-02",
        "taxable_value": "500.00",
        "igst": "90.00",
        "cgst": "0.00",
        "sgst": "0.00",
        "cess": "0.00",
        "source_row": 3,
    }]
    purchase = [{
        **gstr2b[1],
        "source_row": 2,
    }, {
        **gstr2b[2],
        "taxable_value": "550.00",
        "source_row": 3,
    }, {
        **gstr2b[0],
        "invoice_number": "INV-003",
        "source_row": 4,
    }]

    response = client.post(
        "/api/v1/reconciliation/preview",
        json={"gstr2b_records": gstr2b, "purchase_records": purchase},
    )

    assert response.status_code == 200
    body = response.json()
    categories = [item["category"] for item in body["results"]]
    assert categories == [
        "missing_in_purchase_register",
        "exact_match",
        "partial_match",
        "missing_in_gstr2b",
    ]
    assert body["rules_version"] == "conservative-key-match-v0.1"
    assert body["results"][2]["differences"][0]["field"] == "taxable_value"


def test_reconciliation_rejects_wrong_content_type() -> None:
    response = client.post(
        "/api/v1/reconciliation/preview",
        content=b"{}",
        headers={"content-type": "text/plain"},
    )

    assert response.status_code == 415


def test_reconciliation_rejects_invalid_utf8_json() -> None:
    response = client.post(
        "/api/v1/reconciliation/preview",
        content=b"\xff",
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Request body must be valid strict UTF-8 JSON."


def test_reconciliation_flags_duplicate_keys_for_manual_review() -> None:
    record = {
        "supplier_gstin": "18AABCA1234F1Z5",
        "recipient_gstin": "18AACCN5678G1Z2",
        "document_type": "invoice",
        "invoice_number": "INV-001",
        "invoice_date": "2026-11-01",
        "taxable_value": "1000.00",
        "igst": "180.00",
        "cgst": "0.00",
        "sgst": "0.00",
        "cess": "0.00",
        "source_row": 2,
    }
    response = client.post(
        "/api/v1/reconciliation/preview",
        json={
            "gstr2b_records": [record, {**record, "source_row": 3}],
            "purchase_records": [record],
        },
    )

    assert response.status_code == 200
    assert response.json()["results"][0]["category"] == "duplicate_candidate"


def test_reconciliation_rejects_invalid_gstin() -> None:
    record = {
        "supplier_gstin": "INVALID",
        "recipient_gstin": "18AACCN5678G1Z2",
        "document_type": "invoice",
        "invoice_number": "INV-001",
        "invoice_date": "2026-11-01",
        "taxable_value": "1000.00",
        "source_row": 2,
    }
    response = client.post(
        "/api/v1/reconciliation/preview",
        json={"gstr2b_records": [record], "purchase_records": []},
    )

    assert response.status_code == 422


def test_synthetic_sample_files_reconcile_all_expected_categories() -> None:
    sample_dir = Path("samples")
    left = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(sample_dir / "gstr2b-demo.csv").read_bytes(),
        headers=HEADERS,
    )
    right = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=purchase_register",
        content=(sample_dir / "purchase-register-demo.csv").read_bytes(),
        headers=HEADERS,
    )

    assert left.status_code == 200
    assert right.status_code == 200
    assert left.json()["invalid_record_count"] == 0
    assert right.json()["invalid_record_count"] == 0

    result = client.post(
        "/api/v1/reconciliation/preview",
        json={
            "gstr2b_records": left.json()["records"],
            "purchase_records": right.json()["records"],
        },
    )

    assert result.status_code == 200
    counts = result.json()["category_counts"]
    assert counts == {
        "duplicate_candidate": 1,
        "exact_match": 1,
        "missing_in_gstr2b": 1,
        "missing_in_purchase_register": 1,
        "partial_match": 1,
    }


def test_reconciliation_requires_both_sides_to_have_records() -> None:
    response = client.post(
        "/api/v1/reconciliation/preview",
        json={"gstr2b_records": [], "purchase_records": []},
    )

    assert response.status_code == 422


def test_preview_api_is_disabled_when_environment_is_unset(monkeypatch) -> None:
    monkeypatch.delenv("FINANCE_HELPER_ENV", raising=False)
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(CSV_HEADER + VALID_ROW).encode(),
        headers=HEADERS,
    )

    assert response.status_code == 503


def test_csv_preview_rejects_row_count_above_limit(monkeypatch) -> None:
    from backend.app.api.routes import reconciliation

    monkeypatch.setattr(reconciliation, "MAX_ROWS", 1)
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(CSV_HEADER + VALID_ROW + VALID_ROW.replace("INV-001", "INV-002")).encode(),
        headers=HEADERS,
    )

    assert response.status_code == 413


def test_reconciliation_rejects_oversized_json_body(monkeypatch) -> None:
    from backend.app.api.routes import reconciliation

    monkeypatch.setattr(reconciliation, "MAX_RECONCILIATION_BODY_BYTES", 10)
    response = client.post(
        "/api/v1/reconciliation/preview",
        content=b'{"gstr2b_records": [], "purchase_records": []}',
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 413


def test_csv_preview_rejects_invalid_dates_and_money_values() -> None:
    invalid_rows = (
        VALID_ROW.replace("2026-11-01", "2026-02-30")
        + VALID_ROW.replace("1000.00", "-1.00")
        + VALID_ROW.replace("180.00", "180.001")
        + VALID_ROW.replace("1000.00", "1e3")
        + VALID_ROW.replace("1000.00", "1000000000000.00")
        + VALID_ROW.replace("2026-11-01", "20261101")
    )
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(CSV_HEADER + invalid_rows).encode(),
        headers=HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid_record_count"] == 0
    assert body["invalid_record_count"] == 6


def test_bounded_body_reader_stops_consuming_chunks_after_limit() -> None:
    class ChunkedRequest:
        def __init__(self, chunks: list[bytes]) -> None:
            self.chunks = chunks
            self.read_count = 0

        async def stream(self):
            for chunk in self.chunks:
                self.read_count += 1
                yield chunk

    request = ChunkedRequest([b"abc", b"def", b"must-not-be-read"])

    async def read() -> bytes:
        return await _read_bounded_body(request, 5, "body too large")

    with pytest.raises(HTTPException) as raised:
        asyncio.run(read())

    assert raised.value.status_code == 413
    assert raised.value.detail == "body too large"
    assert request.read_count == 2


def test_bounded_body_reader_returns_complete_body_within_limit() -> None:
    class ChunkedRequest:
        async def stream(self):
            yield b"abc"
            yield b"def"

    async def read() -> bytes:
        return await _read_bounded_body(ChunkedRequest(), 6, "body too large")

    assert asyncio.run(read()) == b"abcdef"


def test_csv_preview_rejects_blank_required_amount_fields() -> None:
    blank_taxable = VALID_ROW.replace("1000.00", "")
    blank_tax = VALID_ROW.replace("180.00", "")
    response = client.post(
        "/api/v1/reconciliation/imports/preview?source_type=gstr2b",
        content=(CSV_HEADER + blank_taxable + blank_tax).encode(),
        headers=HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valid_record_count"] == 0
    assert body["invalid_record_count"] == 2
    assert "taxable_value is required" in body["errors"][0]["message"]
    assert "igst is required" in body["errors"][1]["message"]



def test_reconciliation_rejects_duplicate_json_object_keys() -> None:
    body = '{"gstr2b_records":[],"gstr2b_records":[],"purchase_records":[]}'
    response = client.post(
        "/api/v1/reconciliation/preview",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "JSON objects must not contain duplicate keys."


def test_reconciliation_rejects_duplicate_nested_json_keys() -> None:
    body = (
        '{"gstr2b_records":[{"supplier_gstin":"18AABCA1234F1Z5",'
        '"recipient_gstin":"18AACCN5678G1Z2","document_type":"invoice",'
        '"invoice_number":"INV-001","invoice_number":"INV-999",'
        '"invoice_date":"2026-11-01","taxable_value":"1000.00",'
        '"source_row":2}],"purchase_records":[{"supplier_gstin":"18AABCA1234F1Z5",'
        '"recipient_gstin":"18AACCN5678G1Z2","document_type":"invoice",'
        '"invoice_number":"INV-001","invoice_date":"2026-11-01",'
        '"taxable_value":"1000.00","source_row":2}]}'
    )
    response = client.post(
        "/api/v1/reconciliation/preview",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "JSON objects must not contain duplicate keys."


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_reconciliation_rejects_nonstandard_json_numeric_constants(constant: str) -> None:
    body = (
        '{"gstr2b_records":[{"supplier_gstin":"18AABCA1234F1Z5",'
        '"recipient_gstin":"18AACCN5678G1Z2","document_type":"invoice",'
        '"invoice_number":"INV-001","invoice_date":"2026-11-01",'
        '"taxable_value":' + constant + ',"source_row":2}],'
        '"purchase_records":[{"supplier_gstin":"18AABCA1234F1Z5",'
        '"recipient_gstin":"18AACCN5678G1Z2","document_type":"invoice",'
        '"invoice_number":"INV-001","invoice_date":"2026-11-01",'
        '"taxable_value":"1000.00","source_row":2}]}'
    )
    response = client.post(
        "/api/v1/reconciliation/preview",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "Request body must be valid strict UTF-8 JSON."



def test_reconciliation_exposes_rule_trace_and_manual_review_reason() -> None:
    base = {
        "supplier_gstin": "18AABCA1234F1Z5",
        "recipient_gstin": "18AACCN5678G1Z2",
        "document_type": "invoice",
        "invoice_number": "INV-TRACE",
        "invoice_date": "2026-11-01",
        "taxable_value": "1000.00",
        "igst": "180.00",
        "cgst": "0.00",
        "sgst": "0.00",
        "cess": "0.00",
        "source_row": 2,
    }
    response = client.post(
        "/api/v1/reconciliation/preview",
        json={
            "gstr2b_records": [base, {**base, "source_row": 3}],
            "purchase_records": [{**base, "source_row": 4}],
        },
    )

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["category"] == "duplicate_candidate"
    assert result["rule_id"] == "duplicate-key-ambiguity-v1"
    assert result["requires_manual_review"] is True
    assert result["review_reason"] == "Duplicate invoice-key candidates require manual resolution."
    assert result["gstr2b_rows"] == [2, 3]
    assert result["purchase_rows"] == [4]


def test_exact_match_has_explicit_rule_id_and_no_engine_generated_review_flag() -> None:
    record = {
        "supplier_gstin": "18AABCA1234F1Z5",
        "recipient_gstin": "18AACCN5678G1Z2",
        "document_type": "invoice",
        "invoice_number": "INV-EXACT",
        "invoice_date": "2026-11-01",
        "taxable_value": "1000.00",
        "igst": "180.00",
        "cgst": "0.00",
        "sgst": "0.00",
        "cess": "0.00",
        "source_row": 2,
    }
    response = client.post(
        "/api/v1/reconciliation/preview",
        json={"gstr2b_records": [record], "purchase_records": [record]},
    )

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["category"] == "exact_match"
    assert result["rule_id"] == "exact-key-all-fields-v1"
    assert result["requires_manual_review"] is False
    assert result["review_reason"] is None
    assert result["differences"] == []
    assert "not a determination" in response.json()["disclaimer"]


def test_duplicate_source_rows_are_reported_in_stable_numeric_order() -> None:
    from backend.app.services.reconciliation import InvoiceRecord, reconcile_records

    base = {
        "supplier_gstin": "18AABCA1234F1Z5",
        "recipient_gstin": "18AACCN5678G1Z2",
        "document_type": "invoice",
        "invoice_number": "INV-ORDER",
        "invoice_date": "2026-11-01",
        "taxable_value": "1000.00",
        "igst": "180.00",
        "cgst": "0.00",
        "sgst": "0.00",
        "cess": "0.00",
    }
    first = InvoiceRecord.model_validate({**base, "source_row": 9})
    second = InvoiceRecord.model_validate({**base, "source_row": 3})
    purchase = InvoiceRecord.model_validate({**base, "source_row": 7})

    result = reconcile_records([first, second], [purchase])
    assert result["results"][0]["gstr2b_rows"] == [3, 9]
    assert result["results"][0]["purchase_rows"] == [7]
    assert result["results"][0]["requires_manual_review"] is True


def test_partial_match_exposes_differences_and_review_reason() -> None:
    base = {
        "supplier_gstin": "18AABCA1234F1Z5",
        "recipient_gstin": "18AACCN5678G1Z2",
        "document_type": "invoice",
        "invoice_number": "INV-PARTIAL",
        "invoice_date": "2026-11-01",
        "taxable_value": "1000.00",
        "igst": "180.00",
        "cgst": "0.00",
        "sgst": "0.00",
        "cess": "0.00",
        "source_row": 2,
    }
    purchase = {**base, "taxable_value": "1050.00", "source_row": 5}
    response = client.post(
        "/api/v1/reconciliation/preview",
        json={"gstr2b_records": [base], "purchase_records": [purchase]},
    )

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["category"] == "partial_match"
    assert result["rule_id"] == "exact-key-field-differences-v1"
    assert result["requires_manual_review"] is True
    assert result["review_reason"]
    assert result["differences"] == [{
        "field": "taxable_value",
        "gstr2b_value": "1000.00",
        "purchase_value": "1050.00",
    }]

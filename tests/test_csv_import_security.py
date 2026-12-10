"""Security and source-line tests for the bounded Finance Helper CSV parser."""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from backend.app.api.routes.reconciliation import MAX_ROWS, REQUIRED_COLUMNS, _parse_csv


HEADER = ",".join(REQUIRED_COLUMNS)
VALID_ROW = (
    "22AAAAA0000A1Z5,22BBBBB0000B1Z5,invoice,INV-100,"
    "2026-01-15,125.00,0,0,0,0"
)


def csv_bytes(*rows: str, header: str = HEADER) -> bytes:
    return (header + "\n" + "\n".join(rows) + ("\n" if rows else "")).encode("utf-8")


def test_accepts_utf8_bom_and_normalizes_valid_amounts() -> None:
    valid, errors = _parse_csv(b"\xef\xbb\xbf" + csv_bytes(VALID_ROW))

    assert errors == []
    assert len(valid) == 1
    assert valid[0]["source_row"] == 2
    assert str(valid[0]["taxable_value"]) == "125.00"


def test_reports_physical_start_line_after_a_quoted_multiline_record() -> None:
    multiline = (
        '22AAAAA0000A1Z5,22BBBBB0000B1Z5,invoice,"INV-\n100",'
        "2026-01-15,125.00,0,0,0,0"
    )
    valid, errors = _parse_csv(csv_bytes(multiline, VALID_ROW.replace("INV-100", "INV-200")))

    assert errors == []
    assert [row["source_row"] for row in valid] == [2, 4]
    assert valid[0]["invoice_number"] == "INV- 100"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"\xff\xfe", "UTF-8"),
        (csv_bytes(VALID_ROW).replace(b"INV-100", b"INV-\x00" + b"100"), "null characters"),
    ],
)
def test_rejects_invalid_encoding_and_null_bytes(content: bytes, message: str) -> None:
    with pytest.raises(HTTPException) as rejected:
        _parse_csv(content)

    assert rejected.value.status_code == 422
    assert message in str(rejected.value.detail)


def test_rejects_duplicate_headers() -> None:
    duplicate_header = HEADER + ",invoice_number"
    with pytest.raises(HTTPException) as rejected:
        _parse_csv(csv_bytes(VALID_ROW, header=duplicate_header))

    assert rejected.value.status_code == 422
    assert "duplicate column names" in str(rejected.value.detail)


def test_rejects_unexpected_or_missing_columns() -> None:
    missing_header = ",".join(REQUIRED_COLUMNS[:-1])
    with pytest.raises(HTTPException) as missing:
        _parse_csv(csv_bytes(",".join(VALID_ROW.split(",")[:-1]), header=missing_header))
    assert missing.value.status_code == 422

    extra_header = HEADER + ",unexpected"
    with pytest.raises(HTTPException) as extra:
        _parse_csv(csv_bytes(VALID_ROW + ",value", header=extra_header))
    assert extra.value.status_code == 422


def test_records_row_with_more_values_as_invalid_without_shifting_later_rows() -> None:
    valid, errors = _parse_csv(csv_bytes(VALID_ROW + ",unexpected", VALID_ROW.replace("INV-100", "INV-200")))

    assert len(valid) == 1
    assert valid[0]["source_row"] == 3
    assert errors == [{"row": 2, "message": "Row contains more values than the header."}]


def test_invalid_amount_is_reported_against_physical_source_line() -> None:
    invalid = VALID_ROW.replace("125.00", "-125.00")
    valid, errors = _parse_csv(csv_bytes(invalid))

    assert valid == []
    assert len(errors) == 1
    assert errors[0]["row"] == 2
    assert "taxable_value" in errors[0]["message"]


def test_rejects_malformed_quoted_csv_with_http_422() -> None:
    malformed = (HEADER + '\n"unterminated,field\n').encode("utf-8")

    with pytest.raises(HTTPException) as rejected:
        _parse_csv(malformed)

    assert rejected.value.status_code == 422
    assert "malformed" in str(rejected.value.detail).lower()


def test_enforces_maximum_data_record_count() -> None:
    content = csv_bytes(*([VALID_ROW] * (MAX_ROWS + 1)))

    with pytest.raises(HTTPException) as rejected:
        _parse_csv(content)

    assert rejected.value.status_code == 413
    assert f"{MAX_ROWS:,}-row limit" in str(rejected.value.detail)


def test_rejects_malformed_quoted_header_with_http_422() -> None:
    malformed = b'"unterminated header,supplier_gstin\\n' + VALID_ROW.encode("utf-8")

    with pytest.raises(HTTPException) as rejected:
        _parse_csv(malformed)

    assert rejected.value.status_code == 422
    assert "malformed" in str(rejected.value.detail).lower()

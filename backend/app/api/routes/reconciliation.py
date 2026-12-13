"""Bounded CSV preview and stateless reconciliation endpoints.

No uploaded file or taxpayer record is persisted. This router is for local development
with synthetic fixtures only until authentication, tenancy, storage and security gates exist.
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import re
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, ValidationError

from backend.app.services.reconciliation import InvoiceRecord, reconcile_records

router = APIRouter(prefix="/reconciliation", tags=["reconciliation-preview"])

MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_ROWS = 5_000
PREVIEW_ROWS = 25
MAX_RECONCILIATION_BODY_BYTES = 8 * 1024 * 1024
MONEY_PATTERN = re.compile(r"^[0-9]+(?:\.[0-9]{1,2})?$")
REQUIRED_COLUMNS = [
    "supplier_gstin",
    "recipient_gstin",
    "document_type",
    "invoice_number",
    "invoice_date",
    "taxable_value",
    "igst",
    "cgst",
    "sgst",
    "cess",
]


class DuplicateJSONKeyError(ValueError):
    """Raised when a JSON object repeats a key instead of failing closed."""


def _reject_duplicate_json_keys(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJSONKeyError(key)
        result[key] = value
    return result


def _reject_nonstandard_json_constant(value: str) -> None:
    raise ValueError(f"Non-standard JSON numeric constant is not allowed: {value}")


class ReconciliationRequest(BaseModel):
    gstr2b_records: list[InvoiceRecord] = Field(min_length=1, max_length=MAX_ROWS)
    purchase_records: list[InvoiceRecord] = Field(min_length=1, max_length=MAX_ROWS)


def _ensure_development_preview() -> None:
    if os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() != "development":
        raise HTTPException(
            status_code=503,
            detail="Preview imports are disabled in production until security controls are implemented.",
        )




async def _read_bounded_body(request: Request, max_bytes: int, detail: str) -> bytes:
    """Read request chunks only up to the configured byte limit."""
    chunks: list[bytes] = []
    total_bytes = 0
    async for chunk in request.stream():
        total_bytes += len(chunk)
        if total_bytes > max_bytes:
            raise HTTPException(status_code=413, detail=detail)
        chunks.append(chunk)
    return b"".join(chunks)


def _parse_money(value: str, row_number: int, column: str) -> Decimal:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"Row {row_number}: {column} is required; use 0 for a zero amount.")
    if not MONEY_PATTERN.fullmatch(normalized):
        raise ValueError(f"Row {row_number}: {column} must be a plain decimal with at most 2 decimal places.")
    if len(normalized.replace(".", "")) > 14:
        raise ValueError(f"Row {row_number}: {column} exceeds the supported amount precision.")
    try:
        amount = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"Row {row_number}: {column} must be a decimal amount.") from exc
    if not amount.is_finite() or amount < 0 or amount.as_tuple().exponent < -2:
        raise ValueError(f"Row {row_number}: {column} must be non-negative with at most 2 decimal places.")
    if amount > Decimal("999999999999.99"):
        raise ValueError(f"Row {row_number}: {column} exceeds the supported amount limit.")
    return amount.quantize(Decimal("0.01"))


def _parse_csv(content: bytes) -> tuple[list[dict], list[dict]]:
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="CSV must use UTF-8 encoding.") from exc
    if "\x00" in decoded:
        raise HTTPException(status_code=422, detail="CSV contains invalid null characters.")

    reader = csv.DictReader(io.StringIO(decoded, newline=""), strict=True)
    try:
        headers = reader.fieldnames or []
    except csv.Error as exc:
        raise HTTPException(status_code=422, detail="CSV structure is malformed.") from exc
    if len(headers) != len(set(headers)):
        raise HTTPException(status_code=422, detail="CSV contains duplicate column names.")
    normalized_headers = [header.strip().lower() for header in headers]
    if normalized_headers != headers:
        # Do not silently rewrite columns; the published template is exact.
        raise HTTPException(status_code=422, detail="Column names must be lowercase and match the Finance Helper CSV template.")
    missing = [column for column in REQUIRED_COLUMNS if column not in headers]
    extra = [column for column in headers if column not in REQUIRED_COLUMNS]
    if missing or extra:
        # Do not echo caller-controlled header strings: they can contain
        # sensitive identifiers and are not needed to explain the failure.
        raise HTTPException(
            status_code=422,
            detail="CSV columns do not match the supported template.",
        )

    valid_rows: list[dict] = []
    errors: list[dict] = []
    data_row_count = 0
    previous_line_number = reader.line_num
    try:
        for row in reader:
            data_row_count += 1
            # DictReader iterates logical CSV records. Track physical source lines
            # separately because quoted fields may legally span multiple lines.
            row_number = previous_line_number + 1
            previous_line_number = reader.line_num
            if data_row_count > MAX_ROWS:
                raise HTTPException(status_code=413, detail=f"CSV exceeds the {MAX_ROWS:,}-row limit.")
            if None in row:
                errors.append({"row": row_number, "message": "Row contains more values than the header."})
                continue
            try:
                date_text = (row.get("invoice_date") or "").strip()
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date_text):
                    raise ValueError("invoice_date must use the YYYY-MM-DD format.")
                invoice_date = date.fromisoformat(date_text)
                document_type = (row.get("document_type") or "").strip().lower()
                if document_type not in {"invoice", "credit_note", "debit_note"}:
                    raise ValueError("document_type must be invoice, credit_note or debit_note.")
                parsed = {
                    "supplier_gstin": (row.get("supplier_gstin") or "").strip().upper(),
                    "recipient_gstin": (row.get("recipient_gstin") or "").strip().upper(),
                    "document_type": document_type,
                    "invoice_number": (row.get("invoice_number") or "").strip(),
                    "invoice_date": invoice_date.isoformat(),
                    "taxable_value": _parse_money(row.get("taxable_value") or "", row_number, "taxable_value"),
                    "igst": _parse_money(row.get("igst") or "", row_number, "igst"),
                    "cgst": _parse_money(row.get("cgst") or "", row_number, "cgst"),
                    "sgst": _parse_money(row.get("sgst") or "", row_number, "sgst"),
                    "cess": _parse_money(row.get("cess") or "", row_number, "cess"),
                    "source_row": row_number,
                }
                validated = InvoiceRecord.model_validate(parsed)
                valid_rows.append(validated.model_dump(mode="json"))
            except ValidationError as exc:
                issues = exc.errors(include_url=False, include_context=False, include_input=False)
                message = "; ".join(
                    f"{'.'.join(str(part) for part in issue.get('loc', []))}: {issue.get('msg', 'Invalid value')}"
                    for issue in issues
                )
                errors.append({"row": row_number, "message": message[:300]})
            except ValueError as exc:
                errors.append({"row": row_number, "message": str(exc)[:300]})
    except csv.Error as exc:
        raise HTTPException(status_code=422, detail="CSV structure is malformed.") from exc

    return valid_rows, errors


@router.post("/imports/preview", summary="Validate and preview a standard Finance Helper CSV")
async def preview_import(
    request: Request,
    source_type: Literal["gstr2b", "purchase_register"] = Query(...),
) -> dict:
    _ensure_development_preview()
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "text/csv":
        raise HTTPException(status_code=415, detail="Send the file as text/csv.")
    declared_length = request.headers.get("content-length")
    if declared_length and declared_length.isdigit() and int(declared_length) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail=f"CSV exceeds the {MAX_FILE_BYTES // (1024 * 1024)} MB limit.")
    content = await _read_bounded_body(
        request,
        MAX_FILE_BYTES,
        f"CSV exceeds the {MAX_FILE_BYTES // (1024 * 1024)} MB limit.",
    )
    if not content:
        raise HTTPException(status_code=422, detail="CSV file is empty.")

    valid_rows, errors = _parse_csv(content)
    return {
        "source_type": source_type,
        "file_sha256": hashlib.sha256(content).hexdigest(),
        "file_bytes": len(content),
        "valid_record_count": len(valid_rows),
        "invalid_record_count": len(errors),
        "preview": valid_rows[:PREVIEW_ROWS],
        "records": valid_rows,
        "errors": errors[:50],
        "errors_truncated": len(errors) > 50,
        "persisted": False,
        "message": "Preview only. The uploaded bytes and parsed rows are discarded after this request.",
    }


@router.post("/preview", summary="Run conservative deterministic reconciliation")
async def preview_reconciliation(request: Request) -> dict:
    _ensure_development_preview()
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Send reconciliation records as application/json.")
    declared_length = request.headers.get("content-length")
    if declared_length and declared_length.isdigit() and int(declared_length) > MAX_RECONCILIATION_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Reconciliation request exceeds the 8 MiB limit.")
    raw_body = await _read_bounded_body(
        request,
        MAX_RECONCILIATION_BODY_BYTES,
        "Reconciliation request exceeds the 8 MiB limit.",
    )
    try:
        decoded_text = raw_body.decode("utf-8")
        decoded = json.loads(
            decoded_text,
            object_pairs_hook=_reject_duplicate_json_keys,
            parse_constant=_reject_nonstandard_json_constant,
        )
        payload = ReconciliationRequest.model_validate(decoded)
    except DuplicateJSONKeyError as exc:
        raise HTTPException(
            status_code=422,
            detail="JSON objects must not contain duplicate keys.",
        ) from exc
    except ValidationError as exc:
        detail = exc.errors(include_url=False, include_context=False, include_input=False)
        raise HTTPException(status_code=422, detail=detail) from exc
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=422,
            detail="Request body must be valid strict UTF-8 JSON.",
        ) from exc
    return reconcile_records(payload.gstr2b_records, payload.purchase_records)

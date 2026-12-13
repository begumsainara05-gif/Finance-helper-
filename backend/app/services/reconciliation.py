"""Deterministic, explainable reconciliation helpers.

This module is intentionally stateless: it does not persist source records or results.
The rules are conservative engineering defaults, not CA-approved tax rules.
"""
from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


RULES_VERSION = "conservative-key-match-v0.1"
GSTIN_PATTERN = re.compile(r"^[0-9A-Z]{15}$")


class InvoiceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_gstin: str = Field(min_length=15, max_length=15)
    recipient_gstin: str = Field(min_length=15, max_length=15)
    document_type: Literal["invoice", "credit_note", "debit_note"]
    invoice_number: str = Field(min_length=1, max_length=64)
    invoice_date: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    taxable_value: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    igst: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=14, decimal_places=2)
    cgst: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=14, decimal_places=2)
    sgst: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=14, decimal_places=2)
    cess: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=14, decimal_places=2)
    source_row: int = Field(ge=1)

    @field_validator("supplier_gstin", "recipient_gstin")
    @classmethod
    def validate_gstin(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not GSTIN_PATTERN.fullmatch(normalized):
            raise ValueError("GSTIN must contain exactly 15 uppercase letters or digits")
        return normalized

    @field_validator("invoice_number")
    @classmethod
    def normalize_invoice_number(cls, value: str) -> str:
        normalized = " ".join(value.strip().split())
        if not normalized:
            raise ValueError("Invoice number cannot be blank.")
        return normalized

    @field_validator("invoice_date")
    @classmethod
    def validate_invoice_date(cls, value: str) -> str:
        from datetime import date
        date.fromisoformat(value)
        return value


def _validate_gstin(value: str) -> str:
    normalized = value.strip().upper()
    if not GSTIN_PATTERN.fullmatch(normalized):
        raise ValueError("GSTIN must contain exactly 15 uppercase letters or digits")
    return normalized


def invoice_key(record: InvoiceRecord) -> tuple[str, str, str]:
    # Deliberately does not remove punctuation or apply fuzzy matching.
    return (
        _validate_gstin(record.supplier_gstin),
        record.document_type,
        " ".join(record.invoice_number.strip().upper().split()),
    )


def _differences(left: InvoiceRecord, right: InvoiceRecord) -> list[dict[str, str]]:
    fields = (
        "recipient_gstin",
        "invoice_date",
        "taxable_value",
        "igst",
        "cgst",
        "sgst",
        "cess",
    )
    result: list[dict[str, str]] = []
    for field in fields:
        a = getattr(left, field)
        b = getattr(right, field)
        if a != b:
            result.append({"field": field, "gstr2b_value": str(a), "purchase_value": str(b)})
    return result


def reconcile_records(
    gstr2b_records: list[InvoiceRecord],
    purchase_records: list[InvoiceRecord],
) -> dict:
    """Return deterministic matches and unmatched rows without mutating inputs.

    Duplicate invoice keys are deliberately left unresolved. Their source-row
    references are sorted so equivalent input permutations produce identical
    review workpapers rather than inheriting upload order.
    """
    left: dict[tuple[str, str, str], list[InvoiceRecord]] = defaultdict(list)
    right: dict[tuple[str, str, str], list[InvoiceRecord]] = defaultdict(list)

    for record in gstr2b_records:
        left[invoice_key(record)].append(record)
    for record in purchase_records:
        right[invoice_key(record)].append(record)

    results: list[dict] = []
    for key in sorted(set(left) | set(right)):
        left_rows = left.get(key, [])
        right_rows = right.get(key, [])
        if len(left_rows) > 1 or len(right_rows) > 1:
            results.append({
                "category": "duplicate_candidate",
                "match_key": {"supplier_gstin": key[0], "document_type": key[1], "invoice_number": key[2]},
                "gstr2b_rows": sorted(row.source_row for row in left_rows),
                "purchase_rows": sorted(row.source_row for row in right_rows),
                "differences": [],
                "explanation": "More than one source row shares the conservative invoice key; manual review is required.",
            })
        elif not left_rows:
            row = right_rows[0]
            results.append({
                "category": "missing_in_gstr2b",
                "match_key": {"supplier_gstin": key[0], "document_type": key[1], "invoice_number": key[2]},
                "gstr2b_rows": [],
                "purchase_rows": [row.source_row],
                "differences": [],
                "explanation": "A purchase-register row has no unique invoice-key candidate in the GSTR-2B input.",
            })
        elif not right_rows:
            row = left_rows[0]
            results.append({
                "category": "missing_in_purchase_register",
                "match_key": {"supplier_gstin": key[0], "document_type": key[1], "invoice_number": key[2]},
                "gstr2b_rows": [row.source_row],
                "purchase_rows": [],
                "differences": [],
                "explanation": "A GSTR-2B row has no unique invoice-key candidate in the purchase-register input.",
            })
        else:
            differences = _differences(left_rows[0], right_rows[0])
            results.append({
                "category": "exact_match" if not differences else "partial_match",
                "match_key": {"supplier_gstin": key[0], "document_type": key[1], "invoice_number": key[2]},
                "gstr2b_rows": [left_rows[0].source_row],
                "purchase_rows": [right_rows[0].source_row],
                "differences": differences,
                "explanation": (
                    "The conservative invoice key and all compared fields match."
                    if not differences
                    else "The conservative invoice key matches, but one or more compared fields differ."
                ),
            })

    counts: dict[str, int] = defaultdict(int)
    for result in results:
        counts[result["category"]] += 1

    return {
        "rules_version": RULES_VERSION,
        "gstr2b_count": len(gstr2b_records),
        "purchase_count": len(purchase_records),
        "result_count": len(results),
        "category_counts": dict(sorted(counts.items())),
        "results": results,
        "disclaimer": "Comparison output only. It is not a determination of input tax credit eligibility or a tax filing result.",
    }

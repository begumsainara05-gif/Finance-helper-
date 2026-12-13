"""Synthetic regression tests for conservative reconciliation behavior."""
from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.app.services.reconciliation import InvoiceRecord, reconcile_records


def record(*, row: int, invoice: str = "INV-100", value: str = "100.00",
           recipient: str = "18AACCN5678G1Z2") -> InvoiceRecord:
    return InvoiceRecord(
        supplier_gstin="18AABCA1234F1Z5",
        recipient_gstin=recipient,
        document_type="invoice",
        invoice_number=invoice,
        invoice_date="2026-11-01",
        taxable_value=Decimal(value),
        igst=Decimal("18.00"),
        cgst=Decimal("0.00"),
        sgst=Decimal("0.00"),
        cess=Decimal("0.00"),
        source_row=row,
    )


def test_duplicate_groups_are_never_arbitrarily_paired_and_rows_are_stable() -> None:
    left = [record(row=9), record(row=3)]
    right = [record(row=8)]
    first = reconcile_records(left, right)
    second = reconcile_records(list(reversed(left)), right)

    assert first == second
    item = first["results"][0]
    assert item["category"] == "duplicate_candidate"
    assert item["gstr2b_rows"] == [3, 9]
    assert item["purchase_rows"] == [8]
    assert item["differences"] == []


def test_multiple_purchase_candidates_are_ambiguous_not_a_match() -> None:
    result = reconcile_records(
        [record(row=2)],
        [record(row=7), record(row=4)],
    )

    assert result["results"][0]["category"] == "duplicate_candidate"
    assert result["results"][0]["purchase_rows"] == [4, 7]


def test_same_invoice_key_with_changed_recipient_is_a_reviewable_difference() -> None:
    result = reconcile_records(
        [record(row=2)],
        [record(row=3, recipient="18ZZZZA9999Z1Z9")],
    )

    item = result["results"][0]
    assert item["category"] == "partial_match"
    assert item["differences"] == [{
        "field": "recipient_gstin",
        "gstr2b_value": "18AACCN5678G1Z2",
        "purchase_value": "18ZZZZA9999Z1Z9",
    }]


def test_decimal_values_compare_at_exact_paise_precision_without_float_rounding() -> None:
    result = reconcile_records(
        [record(row=2, value="10.50")],
        [record(row=3, value="10.5")],
    )

    assert result["results"][0]["category"] == "exact_match"
    assert result["results"][0]["differences"] == []


@pytest.mark.parametrize("value", ["10.501", "10.505", "-0.01"])
def test_engine_rejects_sub_paise_or_negative_amounts(value: str) -> None:
    with pytest.raises(ValidationError):
        record(row=2, value=value)


def test_engine_rejects_missing_required_fields_and_unexpected_fields() -> None:
    payload = record(row=2).model_dump()
    del payload["supplier_gstin"]
    with pytest.raises(ValidationError):
        InvoiceRecord.model_validate(payload)

    payload = record(row=2).model_dump()
    payload["unreviewed_tax_field"] = "100"
    with pytest.raises(ValidationError):
        InvoiceRecord.model_validate(payload)


def test_results_are_stable_when_input_groups_are_permuted() -> None:
    left = [record(row=5, invoice="INV-B"), record(row=2, invoice="INV-A")]
    right = [record(row=8, invoice="INV-B"), record(row=7, invoice="INV-A")]
    forward = reconcile_records(left, right)
    reversed_input = reconcile_records(list(reversed(left)), list(reversed(right)))

    assert forward == reversed_input
    assert [item["match_key"]["invoice_number"] for item in forward["results"]] == [
        "INV-A", "INV-B"
    ]

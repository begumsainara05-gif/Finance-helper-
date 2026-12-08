# Reconciliation Engine Specification

## Purpose
Compare supported GSTR-2B and purchase-register records and create explainable results for professional review. The engine does not determine legal ITC eligibility.

## Pipeline
Parse → preserve raw values → validate → normalize → identify duplicates → generate candidate pairs → apply versioned deterministic rules → classify → create exceptions → persist immutable run metadata.

## Candidate signals
Supplier/recipient GSTIN, document type, normalized document number, date, taxable value and tax components. Exact hierarchy and tolerances require CA approval and empirical testing.

## Categories
Exact match; probable match; partial match; missing in purchase register; missing in GSTR-2B; duplicate candidate; needs review.

## Explainability
Persist rule ID/version, compared fields, raw and normalized values, differences, candidate rationale, source record IDs, run ID and timestamp. If a result cannot be explained, send it to needs review.

## Edge cases
Duplicate records, invoice-number formatting, credit/debit notes, amendments, period boundaries and unsupported schemas. Never delete ambiguous records or silently apply tolerances.

## Quality metrics
Precision, recall, false-positive/negative rates, ambiguous-case rate, manual override rate and processing time. Same inputs + same rules version/configuration must produce reproducible results.

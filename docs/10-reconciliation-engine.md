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


## Implemented explainability contract (2026-12-09)

Each classification now includes a stable `rule_id`, a `requires_manual_review` flag and a nullable `review_reason`. The rule IDs distinguish exact matches, field-difference matches, duplicate-key ambiguity and each one-sided missing category. These IDs complement the existing run-level `rules_version`; they do not change the conservative matching key or introduce fuzzy matching.

Duplicate source-row references are emitted in ascending source-row order. Duplicate candidates are never paired automatically. A partial match includes field-level source values and an explicit review reason. An exact match has no engine-generated review flag, but the overall disclaimer remains: this output is not an ITC eligibility decision or a substitute for professional review.

The rule trace is descriptive metadata, not a confidence score. It must not be interpreted as a probability, tax conclusion or CA-approved rule.

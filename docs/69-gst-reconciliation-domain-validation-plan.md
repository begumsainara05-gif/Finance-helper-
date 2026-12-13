# GST Reconciliation Domain Validation Plan

Status: engineering test plan awaiting qualified CA review.
This is not a tax opinion, filing determination or statement of ITC eligibility.
Data mode: synthetic fixtures only.

## Product boundary
Finance Helper may identify candidate matches, discrepancies and missing records for user review. It must not claim a match proves input tax credit eligibility, filing correctness, supplier compliance or a legal/tax conclusion. Every result must disclose matching basis, source fields, rule version and uncertainty.

## Versioned rule catalog
Every domain rule must have a stable identifier and semantic version; business explanation and authority reference reviewed by a qualified CA; effective-from/to dates and tax-period applicability; input fields, normalization, precision/rounding and null behavior; expected output and severity; positive, negative, boundary and regression fixtures; reviewer, approval date and superseded-by relationship.

Never silently apply today's rule to a historical tax period without confirming its effective date.

## Minimum synthetic test corpus
Build CA-reviewed expected outcomes for:
- exact invoice match and permitted normalization
- supplier GSTIN mismatch, invalid format and missing identifier
- invoice number case, whitespace, punctuation and leading-zero behavior
- invoice date boundary, period boundary and date parsing
- taxable value, tax component and total rounding at supported precision
- IGST versus CGST/SGST classification and place-of-supply edge cases
- duplicate invoice and repeated import/idempotency
- credit notes, debit notes, amendments and original-document linkage
- cancelled, missing, late or amended records
- partial matches and one-to-many/many-to-one candidates
- reverse-charge and other special categories only where explicitly in approved scope
- unsupported columns, malformed rows, blank values and encoding errors
- source file/template version changes and unknown schema versions

Do not invent expected tax treatment. A CA reviewer must provide authoritative expected outcomes and approve each fixture.

## Matching and explanation requirements
- distinguish exact match, probable match, mismatch, missing counterpart and not evaluated
- show which fields matched or differed; never hide a material difference behind a single score
- deterministic results for identical normalized inputs and rule versions
- preserve source references and normalized values separately
- do not use exchange rates, conditional bank offers or inferred values as tax facts
- prevent duplicate records from inflating matched totals
- use decimal arithmetic with explicit precision and rounding; never binary floating point for tax amounts
- preserve import source, file hash, row number, rule version and calculation trace without exposing raw taxpayer data in logs

## Release acceptance
- CA approves rule catalog, effective dates and expected outcomes
- independent reviewer validates corpus and edge cases
- tests pass for each supported template and rule version
- unsupported cases are rejected or marked not evaluated
- UI and exports state results are decision support, not filing or ITC advice
- regression suite runs on every rule change and migration
- no production GST/taxpayer data until legal, privacy, security and operational gates are signed off

## Current status
This document establishes a validation process only. It does not certify current reconciliation rules. A qualified CA must review implemented matching logic and expected results before real taxpayer use.

# CA Review Workbook — v0.1 Import and Reconciliation

**Status: REVIEW PACKET — NOT CA-APPROVED.** This workbook organizes decisions for an independent practicing Chartered Accountant. It is not tax advice, a tax opinion, a GST filing guide or evidence of statutory compliance. All examples are fabricated and must remain synthetic.

## 1. Review objective

Obtain a written, independent decision on whether the current development-only comparison contract is conceptually suitable for a narrowly defined CA-practice workflow, what must change, and what must remain manual. The reviewer should assess source mapping and accounting/tax meaning, not merely whether the software tests pass.

No production release, native GST export support, ITC eligibility conclusion, tax filing or customer-data processing is authorized by this workbook.

## 2. Exact scope submitted for review

The current preview accepts only the Finance Helper standard CSV template documented in docs/16-import-and-reconciliation-preview.md:

- Two input types: GSTR-2B-labelled records and purchase-register-labelled records.
- Required fields: supplier GSTIN, recipient GSTIN, document type, invoice number, invoice date, taxable value, IGST, CGST, SGST and cess.
- Document types: invoice, credit_note, debit_note.
- Dates: ISO YYYY-MM-DD.
- Monetary amounts: non-negative decimal values with at most two decimal places.
- The parser performs a 15-character GSTIN shape check only. It does not establish GSTIN authenticity, checksum validity, registration status or legal identity.
- Native GST portal exports and arbitrary ERP/accounting exports are not supported until their schemas are separately mapped and approved.

The current preview is stateless and development-only. It is not an operational client-data workflow.

## 3. Current engineering rules — proposed for review, not endorsed

Ruleset identifier: conservative-key-match-v0.1

| Rule | Current implementation | Reviewer decision required |
|---|---|---|
| Candidate key | Supplier GSTIN + document type + invoice number; invoice number is trimmed, uppercased and internal whitespace collapsed | Is this key sufficient for candidate grouping? What normalization is safe? |
| Punctuation | Preserved; no punctuation stripping or fuzzy matching | Which formatting variants, if any, may safely normalize? |
| Duplicate key | More than one row on either side becomes duplicate_candidate; no automatic pairing | What duplicate resolution workflow and evidence are required? |
| Unique key | A unique pair is compared field by field | Are these source fields and comparison semantics appropriate? |
| Exact match | Recipient GSTIN, date, taxable value and all tax components equal | Are any fields missing, incorrectly scoped or requiring conditional treatment? |
| Difference | Any compared field difference becomes partial_match with field-level differences | Which differences require separate categories or priority? |
| One-sided row | Classified as missing from the opposite input | What period, amendment or timing context must be considered first? |
| Amounts | Exact decimal comparison; input beyond two decimal places rejected; no tolerance or silent rounding | What precision and rounding policy is appropriate for each source and field? |
| Credit/debit notes | Accepted as document types, but no specialized sign, linkage, amendment or period logic | Define required treatment before these records are used operationally. |

The engine does not determine ITC eligibility, legal entitlement, tax rate correctness, place-of-supply treatment, return-period eligibility, payment conditions or filing readiness.

## 4. Questions requiring explicit CA decisions

For each question, record APPROVE, APPROVE WITH CONDITIONS, REJECT, or OUT OF SCOPE, plus rationale and an example.

### A. Source formats and mapping
1. Which exact GSTR-2B download/export type, portal version, language and schema revision should be supported first?
2. Which exact purchase-register exports and accounting systems are in scope?
3. Are supplier/recipient GSTIN, document type, document number, date, taxable value and tax components mapped correctly for each source?
4. How should blank, unavailable, zero, rounded, negative, amended and repeated source values be represented?
5. Which source fields must be preserved verbatim for audit and review?

### B. Identity and candidate matching
1. Is supplier GSTIN + document type + normalized document number a safe candidate key?
2. Should recipient GSTIN, financial year, document date or another field participate in candidate grouping?
3. Which case, whitespace, slash, hyphen, prefix, leading-zero and punctuation transformations are safe, if any?
4. Should a key collision always remain a duplicate candidate, even if one row appears to be a closer amount/date match?
5. What evidence and human approval are required before a reviewer can resolve duplicates?

### C. Amounts, rounding and differences
1. Confirm source precision and rounding expectations separately for taxable value, IGST, CGST, SGST and cess.
2. Are two-decimal source values appropriate for every supported source?
3. Should values with more than two decimal places be rejected, retained at source precision, or handled through a source-specific rule?
4. Are any tolerances permitted? If yes, specify field, direction, amount/percentage, source, effective date, rationale and approval owner. Default remains no tolerance.
5. Should tax-component totals be compared to taxable value or other fields? No such derived validation is currently claimed.

### D. Dates, periods and document lifecycle
1. How should invoice date, return period and amendment period be represented?
2. How should late-reported invoices and records appearing in a later period be categorized?
3. What linkage is required for credit notes and debit notes?
4. How should amendments, original-versus-amended records, cancellations and reversals be represented?
5. Which cases must always be escalated instead of classified automatically?

### E. Workpaper and user-facing language
1. Are category names understandable and professionally appropriate?
2. Does the explanation clearly distinguish a comparison result from tax eligibility or a filing conclusion?
3. Which source values, rule identifiers, timestamps and provenance fields must appear in an exported workpaper?
4. What manual reviewer actions and audit evidence are necessary?
5. Which warnings must appear before export or sharing?

## 5. Synthetic review corpus

The following cases are a minimum discussion set, not a tax-answer key. Values are deliberately fabricated and GSTIN-like strings are synthetic placeholders only.

| Case | GSTR-2B-side record | Purchase-side record | Current engine outcome | CA question |
|---|---|---|---|---|
| C01 exact | INV-A; 1,000.00 taxable; 180.00 IGST; 2026-11-01 | Same fields | exact_match | Is equality of these fields sufficient for an exact comparison category? |
| C02 amount difference | INV-B; 500.00 taxable; 90.00 IGST | INV-B; 550.00 taxable; 99.00 IGST | partial_match | What additional accounting context or category is required? |
| C03 missing purchase | INV-C present | No INV-C row | missing_in_purchase_register | What period/amendment checks precede this label? |
| C04 missing portal-side | No INV-D row | INV-D present | missing_in_gstr2b | What source/period checks precede this label? |
| C05 duplicate on left | Two INV-E rows | One INV-E row | duplicate_candidate | What evidence is needed to resolve without arbitrary pairing? |
| C06 duplicate on right | One INV-F row | Two INV-F rows | duplicate_candidate | Same as C05; confirm symmetrical handling. |
| C07 punctuation variant | INV/007 | INV-007 | two different keys; one-sided outcomes | Is punctuation normalization permitted, and under what guardrails? |
| C08 date difference | Same key and amounts; dates differ | Same key and amounts; dates differ | partial_match | Is date a strict comparison field? What lifecycle context matters? |
| C09 credit note | credit_note with positive amounts in template | matching credit_note | Current generic comparison only | Define sign convention, linkage, period and source mapping. |
| C10 amendment | Original and amended document represented as separate source rows | Purchase side contains original only | May become duplicate or one-sided outcome depending on keys | Define amendment lineage and safe treatment. |
| C11 rounding | 10.50 on one side; 10.5 on other | Numerically equal Decimal values | exact_match | Confirm numeric equality and source rounding policy. |
| C12 sub-paise | 10.505 in a source file | Any counterpart | Row rejected by current parser | Confirm whether rejection is appropriate for each supported source. |

No result in this table is an ITC decision. The reviewer must provide the domain-correct expected handling and identify any required extra source fields.

## 6. Evaluation and acceptance proposal

Before reviewing outcomes, the CA and product owner should freeze:
- Source schema/version and mapping for each input.
- A labeled synthetic corpus with expected categories and rationale.
- The definition of a false positive, false negative and unresolved/ambiguous case.
- Minimum acceptable precision/recall or other review thresholds, with rationale.
- Ruleset version and effective date.
- Which cases are always manual-review-only.

Engineering should then run the frozen corpus and provide:
- Exact commit SHA, ruleset version and fixture checksum.
- Confusion matrix and per-category counts.
- False-positive and false-negative examples, not just aggregate percentages.
- Ambiguous/duplicate case outcomes.
- Repeated-run determinism evidence.
- Known limitations and rejected/unsupported source cases.

Do not invent a passing threshold after seeing the results. The CA reviewer and product owner must agree thresholds before the evaluation run.

## 7. Required reviewer record

- Reviewer name and professional designation:
- Membership/practice details verified by the responsible adult owner (do not place personal identifiers in this repository):
- Review date and timezone:
- Source schemas and versions examined:
- Ruleset identifier and exact commit SHA:
- Synthetic corpus version/checksum:
- Decision: APPROVE / APPROVE WITH CONDITIONS / REJECT / OUT OF SCOPE
- Conditions and required changes:
- Rejected rules and rationale:
- Cases requiring manual review:
- Approved customer-facing wording:
- Follow-up owner and due date:
- Signed report reference stored in an access-controlled location:

Do not commit a CA's personal identifiers, signature image, client documents, credentials or private engagement correspondence to this public repository. Store the signed review securely outside the repository and link only to an approved access-controlled evidence reference.

## 8. Change-control requirements after review

A CA decision must not be translated directly into a code change without:
1. A versioned decision entry with rationale and source scope.
2. Updated source mapping and synthetic expected-result fixtures.
3. A ruleset version change when matching semantics change.
4. Regression tests for approved and rejected edge cases.
5. A fresh CI run against the exact commit.
6. A second-person engineering/security review where authorization, tenant data or file handling changes.
7. Updated user-facing limitations and release evidence.

A CA approval of comparison rules does not approve privacy, security, provider configuration, legal notices, storage, backup/recovery, accessibility or production deployment.

## 9. Current decision

**NO-GO for real taxpayer data and production.** This packet is a structured request for independent professional review. The current standard CSV preview and conservative matching rules remain development-only and provisional until all applicable professional, legal, security, provider and operational gates are independently closed.

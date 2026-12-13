# CA Reconciliation Validation Workbook

- Status: **PREPARED FOR INDEPENDENT REVIEW — NOT CA APPROVED**
- Version: 0.1 draft
- Purpose: collect reproducible evidence for source-format and reconciliation-rule approval
- Safety: use fabricated records only; do not include real GSTINs, client names, invoices or taxpayer exports

## 1. Reviewer decision required

A qualified practicing CA must approve or reject each rule family and document the tax/accounting rationale. Engineering tests cannot establish legal ITC eligibility or tax correctness. Finance Helper is a comparison/workpaper aid, not a filing agent or legal decision-maker.

Reviewer record (complete outside the code review before approval):

- Reviewer name and professional membership/registration details:
- Firm/organization:
- Review date and ruleset commit:
- Source export versions reviewed:
- Decision: APPROVED / APPROVED WITH CONDITIONS / REJECTED
- Conditions and exclusions:
- Signature or other verifiable approval evidence:

## 2. Source format inventory

Do not label a file format "supported" until a domain reviewer supplies a lawful, sanitized or fabricated representative sample and signs off the mapping.

| Source | Exact export/report name | Portal/export version or date | File type/encoding | Required columns | Mapping reviewer | State |
|---|---|---|---|---|---|---|
| GSTR-2B | To be confirmed | To be confirmed | To be confirmed | To be mapped | CA | NOT VERIFIED |
| Purchase register | ERP-specific; identify each supported template separately | To be confirmed | To be confirmed | To be mapped | CA + implementer | NOT VERIFIED |
| Credit/debit note data | To be confirmed | To be confirmed | To be confirmed | To be mapped | CA | NOT VERIFIED |
| Amendments/period data | To be confirmed | To be confirmed | To be confirmed | To be mapped | CA | NOT VERIFIED |

Current engineering support is only the explicitly documented Finance Helper standard CSV template in `docs/16-import-and-reconciliation-preview.md`. It is not evidence of native portal or ERP format support.

## 3. Matching rules requiring approval

For every rule, record the decision, rationale, applicable document types/periods, examples, and whether the rule is deterministic or requires manual review.

| Rule ID | Topic | Current engineering behavior | CA decision required |
|---|---|---|---|
| R01 | Candidate key | Supplier GSTIN + document type + normalized invoice number | Confirm fields and normalization by source type |
| R02 | Punctuation/spacing | Trim, uppercase and collapse whitespace; punctuation retained | Confirm safe normalization and collision risk |
| R03 | Exact match | Key and recipient GSTIN, date, taxable value and tax components all equal | Confirm field set and decimal/date semantics |
| R04 | Value/date differences | Any unequal compared field becomes partial match; no tolerance | Define whether any tolerances are lawful/appropriate; default must remain no auto-match |
| R05 | Duplicate keys | Duplicate on either side becomes duplicate candidate | Confirm grouping and manual resolution workflow |
| R06 | Credit/debit notes | Document type is part of key | Confirm sign conventions, linkage and treatment |
| R07 | Amendments | No special amendment logic in current standard CSV rule | Define source lineage and supersession behavior |
| R08 | Period boundaries | No period inference or tax-period eligibility decision | Define reporting-period comparison and boundary cases |
| R09 | Missing records | One-sided records become missing on the other side | Confirm status wording and avoid implying legal conclusions |
| R10 | GSTIN validation | 15-character format check only in standard template | Define whether checksum/registration status is in scope; do not imply government verification |

No engineering change may silently introduce monetary tolerance, fuzzy matching, invoice-number punctuation removal, GSTIN status verification or an ITC eligibility conclusion.

## 4. Synthetic test corpus acceptance matrix

Create at least one positive, negative and boundary fixture per row. Each fixture must include expected category, explanation, source-row lineage and ruleset version.

| Case | Synthetic scenario | Expected safe behavior |
|---|---|---|
| C01 | Identical unique invoice on both sides | Exact match only if every approved comparison field agrees |
| C02 | Same key, different taxable value | Partial match / manual review |
| C03 | Same key, different tax component | Partial match / manual review |
| C04 | Same key, different invoice date | Partial match / manual review |
| C05 | Same key repeated on GSTR-2B side | Duplicate candidate; never silently select one |
| C06 | Same key repeated on purchase side | Duplicate candidate; never silently select one |
| C07 | Same key repeated on both sides | Duplicate candidate; preserve all source rows |
| C08 | Record exists only in GSTR-2B | Missing in purchase register |
| C09 | Record exists only in purchase register | Missing in GSTR-2B |
| C10 | Credit note vs invoice with otherwise same key | Separate document types; reviewer confirms expected mapping |
| C11 | Debit note with amount/sign variation | Manual review until CA-approved sign convention exists |
| C12 | Amended document with original and revised versions | Preserve both source records and lineage; no silent overwrite |
| C13 | Leading zeros/punctuation/whitespace in document number | Test exact configured normalization and collision behavior |
| C14 | Same invoice number from different suppliers | Must not collide across supplier keys |
| C15 | Same supplier/invoice number for different document types | Must remain separate |
| C16 | Boundary dates across tax periods | No automatic period/eligibility inference |
| C17 | Decimal scale and rounding boundary | Deterministic decimal handling; no binary-float drift |
| C18 | Blank/malformed required field | Reject row or mark invalid; never guess |
| C19 | Unsupported column or export schema version | Fail closed with actionable format error |
| C20 | Re-run identical inputs and rules version | Byte-for-byte equivalent logical classifications and stable lineage |

## 5. Metrics and release thresholds

The reviewer and product owner must set thresholds before testing. Do not invent a target after seeing results.

- Precision and recall by category and source type:
- False-positive rate and examples:
- False-negative rate and examples:
- Ambiguous/manual-review rate:
- Duplicate detection precision:
- Parser rejection rate by format/version:
- Reproducibility check result:
- Processing time and maximum supported file size:
- Approved release thresholds and rationale:

A high match rate is not a success metric by itself. False matches are especially important; unresolved ambiguity must remain visible.

## 6. Workpaper and user-facing wording

Review the UI, export and audit evidence for claims that might be mistaken for a tax conclusion. Required wording principles:

- Say "records matched under ruleset X", not "ITC approved".
- Say "difference identified", not "tax error confirmed".
- Show the rule version, source file fingerprints, source-row lineage and run timestamp.
- Make manual review and overrides explicit and attributable.
- Never claim government approval, portal verification or CA certification unless independently evidenced.

## 7. Approval checklist

- [ ] Native source schemas and versions mapped.
- [ ] Every supported field and normalization rule reviewed.
- [ ] Credit/debit notes and amendments reviewed.
- [ ] Period boundaries and rounding reviewed.
- [ ] Synthetic corpus results and error metrics reviewed.
- [ ] False-match examples resolved or explicitly routed to manual review.
- [ ] Workpaper and UI wording approved.
- [ ] Ruleset version and effective date signed off.
- [ ] Change-control and re-review triggers agreed.

Until signed off, native GST/ERP ingestion and tax interpretation remain unsupported; use synthetic standard-CSV fixtures only.

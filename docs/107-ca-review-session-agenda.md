# Independent CA Review Session — v0.1 Agenda and Handoff

**Status: READY TO SCHEDULE — NO CA REVIEW OR APPROVAL HAS OCCURRED.** This document helps the responsible adult business owner prepare a focused professional review. It is not a tax opinion or a request for the CA to approve software based only on a demonstration.

## 1. Meeting objective

Obtain a written, scoped decision from an independent practicing Chartered Accountant on the proposed v0.1 standard-CSV comparison workflow: source mapping, candidate identity, duplicate handling, amount precision, credit/debit notes, amendments, period boundaries, review categories and customer-facing wording.

The CA should be free to reject the design, require changes or exclude cases. Engineering CI results are not evidence of tax correctness.

## 2. Documents to provide

1. docs/22-ca-review-workbook.md — primary decision agenda and synthetic edge-case discussion.
2. docs/96-ca-reconciliation-validation-workbook.md — source inventory, test corpus acceptance and metrics record.
3. docs/10-reconciliation-engine.md — current matching behavior and limitations.
4. docs/16-import-and-reconciliation-preview.md — exact standard CSV template and parser contract.
5. docs/14-decision-log-and-open-questions.md — unresolved product/domain decisions.
6. docs/95-v0.1-release-gate-matrix.md — current release status and independent approval gates.

Provide the CA with a fixed commit SHA and copies of the documents as reviewed. Do not rely on a moving branch name as the review baseline.

## 3. Proposed 60-minute agenda

| Time | Topic | Required output |
|---|---|---|
| 0–5 min | Scope, exclusions and intended users | Confirm this is a comparison/workpaper aid, not filing or ITC automation |
| 5–15 min | Source CSV and field mapping | Approve, conditionally approve or reject each field and source schema |
| 15–25 min | Candidate matching and duplicates | Decide key fields, normalization and manual-resolution rules |
| 25–35 min | Amounts, dates and periods | Decide precision, rounding, tolerances (if any), and period-boundary handling |
| 35–45 min | Credit/debit notes and amendments | Define exclusions, lineage requirements and manual-review categories |
| 45–55 min | Synthetic edge-case walkthrough | Record expected outcome and rationale for each selected case |
| 55–60 min | Decision and next steps | Written decision, conditions, owner and re-review triggers |

If the CA needs more time, split technical source mapping from tax/accounting interpretation. Do not rush to a blanket approval.

## 4. Questions the meeting must resolve

- Which exact GSTR-2B report/export and which purchase-register template, version and encoding are in scope?
- Are all mapped fields and source-row lineage sufficient for a review workpaper?
- Is supplier GSTIN + document type + normalized invoice number an acceptable candidate key?
- Which invoice-number transformations are safe, and which must remain exact?
- What must happen when either side has duplicate candidate keys?
- What precision/rounding behavior is correct for each monetary field and supported source?
- Are tolerances allowed at all? If so, specify exact field, source, limit, rationale and effective date; no tolerance should be implemented by assumption.
- What are the correct exclusions and manual handling for credit notes, debit notes, amendments, cancellations and period differences?
- Which labels or explanations could be misunderstood as an ITC, legal or filing conclusion?
- What synthetic test cases and pre-agreed metrics are required before the rules can be considered acceptable?

## 5. Required written outcome

For every rule family, record APPROVE, APPROVE WITH CONDITIONS, REJECT or OUT OF SCOPE, with:
- rationale and authoritative source/reference where appropriate;
- supported source schema/version and applicable period;
- required fields and normalization;
- synthetic example and expected classification;
- mandatory manual-review conditions;
- customer-facing wording;
- effective date and ruleset version;
- re-review trigger when a source schema, law, rule or behavior changes.

A verbal “looks fine” or a green CI result is not approval. The reviewer must explicitly identify what was reviewed and what was not.

## 6. Safe demonstration protocol

- Use only the fabricated fixtures already in the repository or newly generated synthetic examples.
- Do not request or accept real client GSTINs, invoices, bank statements, exports, credentials or personal data for the demonstration.
- Do not upload CA engagement documents or signed personal records into the public repository.
- Do not connect the demonstration to a live taxpayer account or GST portal.
- Show the exact parser contract, current rule behavior, duplicates, differences and known limitations.
- Make clear that no ITC eligibility, legal entitlement, return filing or tax correctness conclusion is produced.

## 7. Follow-up and approval record

- Responsible adult business owner / meeting organizer:
- CA reviewer and professional designation:
- Engagement scope and date:
- Exact commit SHA and document versions:
- Source schemas reviewed:
- Rule families approved/conditional/rejected/out of scope:
- Conditions and remediation owners:
- Synthetic corpus and metrics to be frozen:
- Written report/evidence location (access-controlled, not public Git):
- Re-review date or trigger:
- Final CA decision and signature/reference:

The responsible adult owner should verify the CA's professional standing and agree any engagement terms directly. Do not publish personal membership identifiers or signature images.

## 8. Current decision

**CA DOMAIN GATE REMAINS BLOCKED.** This is a prepared meeting packet only. No CA has reviewed or approved the current rules. Until written review is complete and all conditions are implemented and retested, retain the current NO-GO decision for real taxpayer data and production.

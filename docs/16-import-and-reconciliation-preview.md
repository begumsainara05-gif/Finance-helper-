# Import and Reconciliation Preview API (Development Only)

## Status and safety boundary

The preview endpoints documented here support a bounded, stateless flow for a **Finance Helper standard CSV template**. They do not claim to parse native GST portal downloads or arbitrary accounting exports. For these preview endpoints, no files, parsed records or reconciliation results are written to a database or object store. A separate authenticated, tenant-authorized development persistence POC exists at `POST /api/v1/imports`; it stores normalized rows and import metadata in the synthetic PostgreSQL schema, but does not retain original file bytes. That POC is also development-only and is not approved for real taxpayer data.

The two preview endpoints in this document are disabled when `FINANCE_HELPER_ENV=production`. They are stateless and do not perform authentication or tenant isolation; use them only in local development with synthetic fixtures. They are disabled by default; explicitly set `FINANCE_HELPER_ENV=development` to enable them. The separate `POST /api/v1/imports` persistence POC enforces token and tenant authorization and also requires development mode, but its identity/database architecture is not production-approved. Interactive API docs and the OpenAPI schema are hidden outside development mode. Do not expose any of these development endpoints publicly or submit real client data.

## Standard CSV template

Two fabricated example files are included in `samples/gstr2b-demo.csv` and `samples/purchase-register-demo.csv`. They intentionally contain exact, partial, missing and duplicate-key cases for testing.

Use UTF-8 CSV with this exact lowercase header row and column order:

```csv
supplier_gstin,recipient_gstin,document_type,invoice_number,invoice_date,taxable_value,igst,cgst,sgst,cess
18AABCA1234F1Z5,18AACCN5678G1Z2,invoice,INV-001,2026-11-01,1000.00,180.00,0.00,0.00,0.00
```

Rules:
- `document_type`: `invoice`, `credit_note` or `debit_note`.
- `invoice_date`: ISO date `YYYY-MM-DD`.
- GSTIN values: 15 uppercase letters/digits (format check only; not a checksum or government validation).
- Monetary values: plain non-negative decimal notation with at most two decimal places (no signs, grouping commas or scientific notation). Every amount cell must be populated; enter `0` for a zero amount rather than leaving it blank.
- Tax fields may be zero; all ten columns are required.
- Maximum file size: 4 MiB. Maximum data rows: 5,000.
- Unsupported columns, duplicate headers, invalid encoding and malformed CSV are rejected.
- Invalid rows are reported with their physical starting line number in the uploaded CSV; quoted fields spanning multiple lines do not shift later source-row references. They are not silently accepted.

## Endpoints

### Validate and preview one CSV

`POST /api/v1/reconciliation/imports/preview?source_type=gstr2b`

Or use `source_type=purchase_register`.

Send the raw file bytes with `Content-Type: text/csv`. The response includes a SHA-256 file fingerprint, valid/invalid row counts, up to 25 display-preview rows, the full validated `records` array for the next in-memory reconciliation request, and up to 50 row errors. It explicitly returns `persisted: false`. The request body and parsed rows are discarded after the response. The browser holds the returned records only while the current preview is open. The frontend provides a two-file workflow that validates both files and then submits their in-memory records for reconciliation.

### Reconcile two validated record arrays

`POST /api/v1/reconciliation/preview`

JSON body:

```json
{
  "gstr2b_records": [],
  "purchase_records": []
}
```

Each record uses the same canonical fields as the CSV plus `source_row` (the one-based CSV line number). Each side is limited to 5,000 records and the JSON request body is limited to 8 MiB.

## Conservative matching rules

Rules version: `conservative-key-match-v0.1`.

1. Candidate key is supplier GSTIN + document type + invoice number after trimming, uppercasing and collapsing whitespace.
2. Punctuation is not removed; no fuzzy matching or monetary tolerance is applied.
3. More than one row for a key on either side becomes `duplicate_candidate` and requires manual review.
4. A unique key on both sides is `exact_match` only when recipient GSTIN, invoice date, taxable value and all tax components are equal.
5. A unique key on both sides with field differences becomes `partial_match`, with field-level values included.
6. Rows found on only one side become `missing_in_purchase_register` or `missing_in_gstr2b`.

Results include source row references, category counts, rules version and a clear explanation. The browser-generated CSV workpaper includes the rules version, generation timestamp, source file SHA-256 fingerprints and category counts for traceability; it is still a preview artifact, not a persisted audit record. The engine is deterministic and stateless. It does not decide ITC eligibility, validate tax treatment, or prepare a GST filing.

## Before real data or production

Still required: CA-reviewed native source schemas and rules; authentication; organization membership and server-side tenant isolation; encrypted quarantine/object storage; malware scanning; durable import/job lifecycle; database persistence and migrations; idempotent jobs; audit event storage; retention/deletion controls; monitoring; backups and restore testing; privacy/legal review; security testing; and explicit production configuration. Do not infer production readiness from passing CI.


## Strict JSON request parsing (2026-12-09)

The reconciliation preview parser rejects duplicate object keys at every nesting level and rejects non-standard numeric constants (`NaN`, `Infinity`, and `-Infinity`). This avoids ambiguous payload interpretation and non-finite monetary inputs. Invalid strict JSON returns HTTP 422. Pydantic schema errors retain their structured validation details. This hardening does not add authentication, persistence or tenant isolation.


## CSV parser boundary tests (2026-12-10)

The parser now tracks physical CSV line positions independently from logical CSV records. A quoted field containing a newline therefore does not shift the source-row references for later records. The parser also converts malformed header quoting into a controlled HTTP 422 response. Automated tests cover UTF-8 BOM handling, invalid UTF-8, null bytes, duplicate/missing/extra headers, extra row values, invalid amounts, malformed quoting and the 5,000-record boundary. This is parser correctness hardening only; it does not expand the accepted template or establish tax correctness.

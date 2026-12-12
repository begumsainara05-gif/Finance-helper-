# File Scan Evidence Policy — Implemented Core Guard

- Status: **provider-neutral evidence validator implemented; storage/scanner integration not implemented**
- Data policy: synthetic fixtures only.
- Code: `backend/app/security/file_scan_policy.py`; tests: `tests/test_file_scan_policy.py`.

## What the code now enforces

The validator accepts evidence only when the source-file UUID, immutable object version, authoritative SHA-256, scanned SHA-256 and scanned object version all match. It requires a positive `clean` verdict, complete scanner identity/version/signature metadata, timezone-aware timestamps, a fresh signature database, bounded scan duration and an object size within the approved limit. Unknown, rejected, stale, incomplete, mismatched or time-invalid evidence is rejected.

Digest comparisons use constant-time comparison. Error messages are fixed policy messages and do not include file contents, customer values, scanner response bodies or provider credentials.

## Critical limitation

This is a pure validation function. It does not establish that a scanner is trustworthy, fetch an object, verify a provider's version semantics, authenticate a worker, persist immutable evidence, authorize a tenant, or perform a database state transition. A caller must not use a successful return as permission to process a file by itself. The current database POC still forces all source files to remain quarantined and current import persistence remains disabled outside development. No clean-state promotion path is enabled.

## Required next integration gates

1. Select and contractually approve private object storage, exact region, encryption/key ownership, immutable version semantics and deny-public-access policy.
2. Implement an adapter that streams bounded bytes from the exact version and computes SHA-256 independently.
3. Select and isolate a malware scanner; define supported file types, signature freshness, timeouts, resource ceilings, retry policy and update monitoring.
4. Persist each attempt in the append-only evidence ledger using a narrowly scoped worker identity.
5. Implement a reviewed atomic transition operation that re-checks current object identity, tenant/client relationship, scan attempt and state under a transaction/row lock.
6. Keep parser workers unable to read quarantine; only a separately authorized clean-object path may supply bytes.
7. Test duplicate delivery, stale leases, object replacement, scanner outage, signature expiry, digest mismatch, tenant mismatch, database outage and deletion failure.
8. Complete independent security review before any real files are accepted.

Until all gates pass, no file is clean, processable or downloadable. Do not create a local fake scanner that returns clean in staging or production.

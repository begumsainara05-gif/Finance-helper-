# File Scan Evidence Policy — Implemented Core Guard

- Status: **Python evidence validator and database atomic scan-result transition implemented in the synthetic POC; provider storage/scanner adapter not implemented**
- Data policy: synthetic fixtures only.
- Code: `backend/app/security/file_scan_policy.py`; tests: `tests/test_file_scan_policy.py`.

## What the code now enforces

The validator accepts evidence only when the source-file UUID, immutable object version, authoritative SHA-256, scanned SHA-256 and scanned object version all match. It requires a positive `clean` verdict, complete scanner identity/version/signature metadata, timezone-aware timestamps, a fresh signature database, bounded scan duration and an object size within the approved limit. Unknown, rejected, stale, incomplete, mismatched or time-invalid evidence is rejected.

Digest comparisons use constant-time comparison. Error messages are fixed policy messages and do not include file contents, customer values, scanner response bodies or provider credentials.

## Integrated database boundary

Migration `database/poc/020_atomic_file_lifecycle_and_retention.sql` adds a dedicated non-login lifecycle owner and scanner-worker role. The worker can call one narrowly scoped SECURITY DEFINER routine but cannot directly read or update source-file rows or scan evidence. That routine locks the tenant-owned file, rechecks exact immutable version and digest, validates fresh scanner metadata and timestamps, appends evidence, and transitions the file atomically. The quarantine trigger still requires all new file records to start quarantined. The API role cannot call the privileged routine.

The Python validator remains an independent pure policy check. Neither the validator nor the SQL routine proves the external scanner actually inspected the provider object; that requires a trusted provider adapter, isolated scanner and workload identity. No parser/download path is enabled by a clean state alone.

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


See [Atomic File Lifecycle and Retention](76-atomic-file-lifecycle-and-retention.md) for the database contract and synthetic integration tests. The storage/scanner adapter and clean-object parser boundary remain disabled.

# Reconciliation Upload and Run UX Hardening

- Status: **development-only UI improvement**
- Applies to: standard Finance Helper CSV import and reconciliation workflow.

## Upload selection safeguards

- Reject empty files, files larger than 4 MiB, and filenames without the `.csv` extension before sending a request.
- Invalid selections clear the affected file selection and any result derived from the prior pair, preventing accidental use of stale input.
- Display the selected filename and readable file size.
- The backend remains authoritative for encoding, CSV structure, row-count limits and field validation.

## Operation coordination

- Preview and persistent-save actions are mutually exclusive.
- File selection and clearing are disabled while either workflow is processing, avoiding changes to the selected inputs during an in-flight operation.
- No reconciliation rules, match classifications, tenant authorization, persistence behavior or production capabilities are changed.

## Validation

- Frontend interaction test covers empty, oversized and non-CSV selections and verifies that rejected files are not uploaded.
- Existing reconciliation tests continue to cover validation errors, preview results, pagination, result invalidation and synthetic sample downloads.

## Boundaries

- Only the documented standard CSV template is supported; native GST portal exports are not claimed.
- The 4 MiB limit is checked in the browser for early feedback and independently enforced by the API.
- This does not add secure file storage, malware scanning, background processing or production readiness. Synthetic records only.

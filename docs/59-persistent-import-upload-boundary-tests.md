# Persistent Import Upload Boundary Tests

- Status: **development-only API boundary regression coverage**
- Endpoint: `POST /api/v1/imports`
- Test module: `tests/test_import_upload_endpoint_guards.py`

## Covered request boundaries

The endpoint tests exercise the route's HTTP upload boundary independently of PostgreSQL:

- Reject non-`text/csv` media types with HTTP 415 before consuming the request body.
- Accept `text/csv` with media-type parameters such as `charset=utf-8`.
- Reject a declared content length above the configured limit with HTTP 413 before reading.
- Enforce the same byte limit for chunked bodies when content length is absent or untrusted, and stop consuming chunks immediately after the limit is exceeded.
- Reject an empty body with HTTP 422.
- Reject malformed idempotency-key syntax before database access.
- Verify that accepted bytes and validated route arguments are passed to the persistence service without mutation.

## Boundary and non-goals

These tests do not prove reverse-proxy/server request limits, streaming behavior through a production ASGI deployment, malware detection, content authenticity, private object storage, antivirus quarantine, retention/deletion, or production authorization. The endpoint remains development-only and must use synthetic data. No original file bytes are retained.

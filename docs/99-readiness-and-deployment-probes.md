# API liveness and readiness probes

## Endpoints

- `GET /api/v1/health` is a liveness check. A 200 response means the API process can answer requests; it does **not** mean persistence or security dependencies are ready.
- `GET /api/v1/ready` is the traffic-readiness check. A deployment platform should send production traffic only when it returns 200.

## Development preview

When `FINANCE_HELPER_ENV=development`, readiness returns `200` with mode `development_preview`. This is explicitly not production readiness and must not be used as a production deployment signal.

## Production dependency probes

Production readiness returns 503 unless all of these controls pass:

- PostgreSQL application pool is open and can execute a read-only `SELECT 1` using a one-second pool-acquisition timeout.
- Shared Redis-backed rate limiting can complete a Redis `PING`.
- Shared Redis-backed token revocation can independently complete a Redis `PING`.
- Private quarantine storage is the reviewed S3 adapter and its bucket-security validation completed during adapter initialization.

Probe failures are converted to boolean false values. The endpoint never returns connection strings, credentials, provider error messages, bucket names or raw customer data. Database and Redis diagnostics are deliberately not propagated to the HTTP response.

The storage check is intentionally an initialization-time validation snapshot. It does not continuously re-fetch S3 bucket policy, IAM permissions or KMS state on every orchestrator probe; doing so would create repeated provider API calls. A production deployment must add external drift detection and periodically revalidate storage controls through a separately governed operational check.

## Current runtime boundary

The API's current startup code opens the PostgreSQL pool only for explicit development mode. Production database, Redis and storage dependencies are not provisioned or activated by this repository change. Therefore production readiness remains expected to return 503. The connectivity probes are defensive behaviour for a future reviewed runtime integration, not evidence that production services exist or are reachable.

A 200 response from liveness must not be interpreted as permission to accept real taxpayer data. A successful synthetic test of the readiness route is not a live provider acceptance test.

## Deployment platform configuration

Configure the platform's liveness probe to use `/api/v1/health` and its readiness probe to use `/api/v1/ready`. Do not configure the liveness probe against readiness: a missing external dependency should keep an instance out of traffic without causing a restart loop.

No production platform was configured or tested as part of this change.

# API liveness and readiness probes

## Endpoints

- `GET /api/v1/health` is a liveness check. A 200 response means the API process can answer requests; it does **not** mean persistence or security dependencies are ready.
- `GET /api/v1/ready` is the traffic-readiness check. A deployment platform should send production traffic only when it returns 200.

## Development preview

When `FINANCE_HELPER_ENV=development`, readiness returns `200` with mode `development_preview`. This is explicitly not production readiness and must not be used as a production deployment signal.

## Production

Production readiness returns 503 until all required controls are present:

- PostgreSQL application pool.
- Shared Redis-backed rate limiting.
- Shared Redis-backed token revocation.
- Private quarantine storage whose bucket security validation succeeded.

The response contains only boolean checks. It must never include connection strings, credentials, provider error messages, bucket names or raw customer data.

At the current v0.1 state, the production database pool and production storage lifecycle are not activated, so a production readiness probe is expected to return 503. This is intentional fail-closed behaviour, not an infrastructure setup guide. A 200 response from liveness must not be interpreted as permission to accept real taxpayer data.

## Deployment platform configuration

Configure the platform's liveness probe to use `/api/v1/health` and its readiness probe to use `/api/v1/ready`. Do not configure the liveness probe against readiness: a missing external dependency should keep an instance out of traffic without causing a restart loop.

No production platform was configured or tested as part of this change.

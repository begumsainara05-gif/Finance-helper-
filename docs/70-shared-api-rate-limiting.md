# Shared API Rate Limiting — Deployment Contract

Status: Redis-backed implementation and fail-closed middleware are in the codebase; no Redis service has been provisioned or verified.

## Scope

- Authentication API paths under `/api/v1/auth/`: 30 requests per client fingerprint per rolling 60-second window.
- API state-changing methods (`POST`, `PUT`, `PATCH`, `DELETE`) outside the auth path: 120 requests per client fingerprint per rolling 60-second window.
- The Redis Lua script performs the rolling-window decision atomically, shared across application workers.
- A blocked request receives HTTP 429, a generic response, and `Retry-After`.
- Redis failures fail closed with HTTP 503. Production never silently falls back to process-local memory.
- The in-memory sliding-window implementation is restricted to explicit development mode and automated tests.

## Required production configuration

- `FINANCE_HELPER_REDIS_URL`: managed Redis URL using `rediss://`, with authentication enabled. Local `redis://` is accepted only in explicit development mode.
- `FINANCE_HELPER_RATE_LIMIT_HMAC_KEY`: high-entropy secret of at least 32 UTF-8 bytes. It is used to derive opaque client fingerprints; raw client addresses are not placed in Redis keys.
- Store secrets in the deployment secret manager. Never commit them, place them in frontend variables, or include them in logs.
- Application startup pings Redis. If the configured store cannot be validated or reached, startup aborts with a generic error.
- If production starts without a configured Redis limiter, authentication requests and API write requests fail closed with HTTP 503. Health/read-only routes remain available.

## Client address and reverse proxies

The application uses the direct ASGI peer address and deliberately ignores caller-supplied `X-Forwarded-For` headers. This prevents spoofing but may group users behind one reverse proxy. Production ingress must either enforce its own rate limits or be designed with an explicitly trusted-proxy address strategy before relying on per-client application limits. Do not enable trust in arbitrary forwarded headers.

## Tuning and operations

The initial limits are conservative defaults, not a measured capacity plan. Before production:
1. Run load and abuse tests with the selected managed Redis tier and actual ingress topology.
2. Set alerting for 429 rates, Redis latency, connection errors and 503 fail-closed responses.
3. Confirm Redis persistence/availability requirements and operational ownership.
4. Revisit limits using legitimate customer traffic and abuse telemetry; document exceptions.
5. Ensure CDN/WAF/gateway controls complement, rather than bypass, application-level authorization.

## Important limitations

This does not implement account-specific login/recovery throttles at the identity provider, bot detection, device reputation, distributed denial-of-service protection, or a trusted-proxy configuration. The identity provider's own login, recovery and invitation controls must also be configured and tested. No Redis service, secret, gateway or production environment has been provisioned by this repository change.

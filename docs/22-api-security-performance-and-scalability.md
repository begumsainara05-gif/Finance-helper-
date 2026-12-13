# API Security, Performance and Scalability Baseline

- Status: **Engineering baseline — requirements and test plan; implementation gated**
- Date: 2026-12-09
- Applies to: FastAPI API, future identity/session layer, PostgreSQL access, background workers and deployment edge
- Data boundary: synthetic fixtures only; no provider, production database, Redis, secrets or deployment is authorized by this document

## Purpose

Define the security and performance controls needed before Finance Helper exposes protected business workflows. The API remains the only business boundary. Controls must fail closed, be observable and be tested under realistic synthetic workloads. Do not add infrastructure merely to appear scalable.

## 1. Access and refresh tokens

### Access tokens
- Use only tokens issued by the selected identity provider or a deliberately reviewed authorization server.
- Verify signature using the provider's published keys and an explicit algorithm allowlist; also verify issuer, audience, expiry, not-before where present, and required subject claims.
- Support key rotation using the provider's key identifier and key set; fail closed for unknown keys, invalid signatures or unavailable verification state.
- Derive the internal actor from the verified subject through a server-controlled identity mapping. Never accept browser-supplied user IDs, roles or organization IDs as proof.
- Keep access tokens short-lived. Set the final lifetime through the identity-provider security review; a 5–15 minute starting range may be evaluated, not treated as a universal rule.
- Do not write bearer tokens to logs, analytics, URLs, browser local storage or application database records.

### Refresh tokens and sessions
- Refresh tokens are long-lived credentials and require stronger protection than access tokens.
- Prefer provider-managed refresh sessions. If Finance Helper ever manages refresh tokens itself, use high-entropy opaque values, store only a cryptographic hash, rotate on every use, detect reuse, revoke the token family/session and support logout/revocation.
- For browser sessions, prefer Secure, HttpOnly, appropriately SameSite cookies over JavaScript-readable storage. If cookies authenticate state-changing requests, implement and test a CSRF defence and strict origin policy.
- For native clients, use platform-provided secure credential storage; never embed credentials in the app bundle.
- Define idle and absolute session expiry, device/session listing and revocation semantics before launch.
- Provider-specific token format and refresh behavior must be confirmed from current official documentation before implementation. Do not mix incompatible provider token flows.

## 2. Rate limiting and abuse controls

- Rate limiting is a release blocker before public API exposure, not a substitute for authentication or authorization.
- Apply layered limits: coarse unauthenticated limits by trusted client IP at the edge; authenticated limits by verified actor and organization; stricter limits for expensive operations such as uploads, parsing, exports and login/refresh.
- Derive identity keys only from trusted proxy metadata and verified claims. Configure trusted proxy hops explicitly; never trust arbitrary `X-Forwarded-For` values.
- Use a shared atomic limiter (for example, Redis or an equivalent managed primitive) when multiple API workers/instances are deployed. An in-process dictionary is acceptable only for isolated local tests; it is not a production limiter.
- Return HTTP 429 with a bounded, useful response and `Retry-After` where known. Avoid disclosing account existence or internal thresholds.
- Define separate burst and sustained limits from measured workloads. Add payload, concurrency, timeout and per-tenant quota limits as complementary controls.
- Ensure a limiter outage follows an explicit fail-closed or carefully bounded fail-open policy per route risk; document and test that decision.
- Test parallel requests, multiple workers, key spoofing, tenant fairness, limiter outages and correct recovery after the window expires.

## 3. Database calls and connection management

- Use a bounded connection pool with explicit maximum size, acquisition timeout and lifecycle management. The pool size must fit the database's connection budget across every API replica and worker.
- Keep transactions short. Set transaction-local tenant context and perform authorization-sensitive queries inside the same transaction; always reset context automatically at transaction end.
- Include explicit organization/client predicates in every tenant query even when RLS is enabled. Never use a privileged bypass role for ordinary user requests.
- Avoid N+1 query patterns; use measured joins/batching and bounded pagination. Do not load entire client, invoice, exception or audit histories into memory.
- Add indexes only for measured access paths and validate important queries with query plans and representative synthetic data.
- Set statement and lock timeouts for request paths. Handle pool exhaustion and transient database errors with bounded retries only for safe/idempotent operations.
- Use idempotency keys for retryable writes; never blindly retry non-idempotent work.
- Record query count, database duration, pool wait time and timeout/error rates without logging SQL parameters or taxpayer data.
- Keep migrations and administrative connections separate from the least-privilege application role.

## 4. Latency and performance

- Measure end-to-end request duration separately from database time, pool wait, parsing/reconciliation time and external-provider time.
- Establish route-level baselines using synthetic fixtures at small, typical and upper-bound sizes. Include cold starts and concurrent requests.
- Track p50, p95 and p99 latency, throughput, error rate, CPU/memory, pool saturation and queue age. Averages alone are insufficient.
- Set initial service objectives only after baseline measurements. Candidate targets can be recorded in a later ADR; do not promise response times without load-test evidence.
- Keep request work bounded. Move large imports, malware scanning, bulk exports and other long-running work to durable background jobs when persistence and queue security are ready.
- Use pagination and response-size limits. Avoid caching sensitive tenant data unless authorization-aware cache keys, invalidation and retention are explicitly designed.
- Add regression thresholds to CI for deterministic microbenchmarks only when stable; run realistic load tests in an isolated environment before pilot release.

## 5. Load balancing and horizontal scaling

- Load balancing is a later deployment concern, not an MVP prerequisite while the API is a single development preview.
- Before running multiple API replicas, make the API stateless: no in-memory session, workflow or rate-limit state may be required for correctness.
- Store shared state in approved durable services; use shared rate-limit state and durable job queues where required.
- Configure TLS termination, request/body/time limits, health and readiness probes, graceful shutdown/connection draining and safe rolling deployments at the edge.
- Ensure the database connection budget accounts for replicas multiplied by each process's pool size and background workers.
- Do not use sticky sessions as a substitute for stateless design or tenant authorization.
- Scale based on measured saturation and service objectives. Document failover, retry and overload behavior before increasing replica count.

## 6. Observability and privacy

- Generate or validate a request/trace ID at the trusted edge and propagate it through API, database and background-job logs.
- Collect structured logs, request/error metrics, latency histograms, database-pool metrics and job queue metrics.
- Redact authorization headers, cookies, tokens, passwords, GSTINs, invoice identifiers, uploaded contents and other sensitive business data.
- Use allowlisted log fields; do not serialize request bodies or exception locals by default.
- Alert on elevated 5xx/429 rates, unusual authentication failures, pool exhaustion, slow queries, queue backlog, storage/scanning failures and backup/restore failures.
- Define retention, access controls and incident response for telemetry itself.

## 7. Implementation sequence

1. **Now, in synthetic development:** establish request timing and correlation IDs; review bounded request sizes, pool/transaction patterns as database code is introduced; add tests and documentation.
2. **Before protected persistent APIs:** implement verified identity, server-side subject mapping, active membership/role checks, transaction-safe tenant context and revocation tests.
3. **Before public pilot:** implement distributed rate limits, safe session/refresh handling, secure storage, monitoring/alerts, backup/restore and load tests.
4. **When traffic justifies it:** add multiple API replicas and a load balancer after statelessness, shared coordination and connection-budget tests pass.

## 8. Release-blocking acceptance tests

- Invalid, expired, wrong-issuer, wrong-audience, wrong-algorithm and unknown-key tokens are rejected.
- Refresh-token rotation, reuse detection, logout, revocation and expiry behave as documented.
- Changing browser-supplied actor/organization/role values never changes server authorization.
- Cross-tenant reads, writes, exports, background jobs and cache lookups are denied.
- Rate limits apply across workers and replicas, return 429 safely and cannot be bypassed by spoofing forwarding headers.
- Database pool exhaustion, slow queries, lock timeouts and transient failures produce bounded, non-disclosing errors.
- Query counts and latency are measured for representative synthetic imports and reconciliation runs.
- Logs and traces contain no credentials or taxpayer/business payloads.
- Load tests demonstrate agreed latency/error objectives at expected pilot concurrency.
- A multi-replica test proves shared rate limits, stateless request handling, graceful shutdown and safe database connection budgeting.

## Current implementation truth

Finance Helper has a provider-neutral access-token verification foundation and a PostgreSQL connection/security test harness, but does not yet have production refresh-token sessions, distributed rate limiting, a database-backed business API, distributed cache, load balancer, production telemetry or load-test evidence. The existing FastAPI preview remains development-only and synthetic-data-only. This document does not claim those controls are implemented.

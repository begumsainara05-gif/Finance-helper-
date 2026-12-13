# Security, Privacy and Compliance

Security is a release requirement because the platform handles sensitive business and tax records.

## Controls
- Strong authentication and session revocation.
- Least-privilege, server-side organization/client authorization.
- TLS in transit; encryption at rest for databases, object storage and backups.
- Central secret management and rotation.
- Restricted support access with audit.
- Sensitive identifier masking and redacted logs.
- Upload allowlists, signature checks, size/row limits, malware scanning and isolated parsing.
- Backups, tested restoration, monitoring and incident response.

## Privacy
Obtain qualified review of the DPDP Act, 2023, DPDP Rules, 2025, commencement schedule and other applicable obligations at launch. Define roles, purpose, notices, lawful basis/consent, minimization, retention, deletion, rights requests, breach handling, processors and cross-border considerations.

## Tax responsibility
A match is a data comparison, not a legal conclusion or proof of ITC eligibility. Have a qualified CA review tax logic. Do not claim government approval or affiliation without formal evidence.

## Launch blockers
No production data while critical/high vulnerabilities, cross-tenant leakage, uncontrolled privileged access, unclear retention or missing recovery evidence remain.


## API boundary hardening in the development preview

- The API defaults to no browser CORS origins outside explicit development mode. Production deployments must configure exact trusted origins; an absent allowlist denies browser origins.
- Reconciliation JSON parsing rejects duplicate object keys and non-standard numeric constants.
- These controls reduce ambiguous input and accidental browser exposure; they do not provide identity, authorization, tenant isolation, rate limiting or protection from non-browser clients.


## Identity verification foundation (2026-12-10)

- Added a provider-neutral FastAPI access-token verification dependency and protected `GET /api/v1/auth/session` identity-check route.
- The verifier requires configured JWKS URL, issuer and API audience; validates RS256/ES256 signature, issuer, audience, expiry, not-before and subject; and fails closed when configuration is missing or invalid.
- JWKS is read only from deployment configuration, not from token headers or request parameters. Remote JWKS and issuer URLs require HTTPS.
- The endpoint returns only `authenticated: true`; it does not expose the provider subject or trust browser-supplied organization/role claims.
- This does not implement registration, email verification, Google OAuth, password recovery, refresh sessions, internal-user mapping, membership/role authorization or protection of reconciliation routes. Provider selection and production integration remain deferred.
- See [23 Authentication & Account Access](23-authentication-and-account-access.md). Do not onboard customers or use real data based on this foundation alone.


## API session, abuse and performance gates

- The access-token verification foundation is not a complete session system. Refresh-token rotation/reuse detection, logout/revocation, idle/absolute expiry and secure browser/native credential storage remain release blockers.
- Before public API exposure, add trusted-edge and verified actor/tenant rate limits. A process-local limiter is not sufficient for multiple workers or replicas; forwarding headers must be trusted only from configured proxy hops.
- Persistent business routes must use bounded pools, transaction-local tenant context, least-privilege roles, explicit tenant predicates, query/lock timeouts and safe idempotent retry behavior.
- Establish synthetic load baselines for p50/p95/p99 latency, throughput, errors, pool wait/saturation and resource use before defining service objectives.
- See [22 API Security & Performance](22-api-security-performance-and-scalability.md). These are requirements, not claims that runtime controls are deployed.

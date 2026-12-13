# Identity and Session Lifecycle — Implementation Contract

Status: provider-neutral contract; not an operational identity integration.
Data mode: synthetic fixtures only until every release gate is independently approved.

## Security objectives
1. A valid access token proves only the issuer-authenticated subject. It does not prove a Finance Helper account, organization membership or permission.
2. Every authorization decision uses current server-side account and membership state.
3. Users, authorized organization administrators and incident responders can invalidate sessions within a documented maximum revocation delay.
4. Tokens, refresh credentials, authorization codes and provider error details never enter logs, analytics, URLs or audit payloads.
5. Provider outages fail closed for protected operations.

## Required lifecycle
- Registration/invitation: verify the intended identity through the selected provider; link an internal account only through an auditable workflow. Never auto-link solely by email string.
- Login: use provider-supported Authorization Code + PKCE for browser clients; validate state, nonce, exact redirect URI, issuer, audience and signing-key policy. Do not implement an implicit flow.
- API access: validate signature, allowed algorithm, issuer, audience, expiry and not-before. Resolve the verified issuer+subject to one internal account. Check current active membership and server-defined permission on every protected request.
- Refresh: use provider-supported rotation and reuse detection where available. Keep refresh credentials out of JavaScript-accessible storage; prefer a backend-for-frontend or provider-approved secure-cookie design. Cookie and CSRF policy depends on deployment topology.
- Logout: terminate the local server-side session and invoke provider logout/revocation where supported. Local logout is not provider-wide logout.
- Revocation: support user logout, administrator-triggered disablement, incident response and compromised credentials. Define and test maximum propagation delay.
- Recovery: use provider-controlled verified recovery, notification, throttling and audit. Support staff must not bypass identity proofing.
- Deprovisioning: disable account and memberships, revoke sessions, and retain only legally required audit records under an approved schedule.

## Required server-side session model
Before production implementation, select and document the identity provider and session architecture. The implementation must include an opaque internal session identifier, internal user binding, provider issuer/subject binding, creation and last-seen times, absolute and idle expiry, revocation timestamp/reason, credential/session version, and correlation identifier. Store only minimum provider references; never persist raw access or refresh tokens in ordinary application tables.

Every request must reject a revoked, expired, disabled or version-mismatched session. If JWT validation is local, document the maximum stale-token acceptance window and how revocation is enforced, such as short access-token lifetime plus server-side session/version lookup or provider introspection. Browser-side token clearing after HTTP 401 is not revocation.

## Mandatory controls
- exact redirect URI allowlist; no wildcard or request-derived callback
- state and nonce validation; PKCE S256
- CSRF protection for cookie-authenticated state-changing requests
- secure, HttpOnly, appropriately SameSite cookies; TLS-only transport
- rate limits and alerting for login, recovery, invitation and revocation
- generic user-facing errors to reduce account enumeration
- auditable admin actions with actor, target, reason, time and correlation ID
- key-rotation and provider-outage drills
- session fixation, replay, token substitution, account-linking and cross-tenant tests

## Acceptance evidence
- provider configuration and approved threat model
- automated tests for callback validation, nonce/state/PKCE, expiry, refresh rotation/reuse, logout, revocation and disabled users
- proof revoked sessions cannot access protected routes within the agreed SLA
- tests for provider outage, JWKS rotation, stale key cache, clock skew and recovery abuse
- independent security review of the actual configured provider and deployed session architecture

## Current status
The repository verifies configured OIDC/JWKS access tokens, separates verified identity from internal account/membership authorization, and now supports local access-token revocation through a SHA-256 fingerprint denylist backed by shared Redis in production (development uses process-local memory). The browser sign-out flow calls the API revocation endpoint before reporting whether server revocation was confirmed. This revokes only the presented Finance Helper API access token; it does not revoke provider refresh tokens, end the identity-provider session, or replace a full server-side session registry. Refresh-token rotation/reuse detection, provider logout, MFA, recovery, account lifecycle administration and provider-specific session management remain unimplemented. No provider is selected. Keep protected persistence disabled outside development. This contract is not evidence those external controls exist.

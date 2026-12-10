# Authentication, Accounts and Organization Access

- Status: **integrated development authentication and tenant-authorization POC; production identity provider not selected**
- Date: 2026-12-10
- Data boundary: synthetic development only; no live customer identity or taxpayer data

## Current implementation

The active development branch contains an end-to-end authentication foundation:

- Browser OIDC Authorization Code + PKCE flow with cryptographically random state and verifier; callback state is checked before code exchange.
- The short-lived OAuth state and PKCE verifier are held in sessionStorage only for the redirect round trip and removed before token exchange.
- Access tokens are held in React memory only; they are not written to localStorage or sessionStorage.
- The frontend verifies the returned access token through the FastAPI session endpoint before loading organizations.
- FastAPI verifies token signature, issuer, API audience, expiry, not-before and subject using a configured JWKS URL and an explicit RS256/ES256 allowlist.
- Organization discovery is based on verified identity and active membership. A selected organization ID is only a workspace target, never proof of authorization.
- Protected business APIs resolve the internal actor, re-check active membership and required permission in the same database transaction as the protected operation.
- PostgreSQL RLS and tenant ownership constraints provide defense-in-depth; explicit organization-scoped API queries remain required.
- A protected API HTTP 401 emits a client-side invalid-session event and clears the in-memory access token, selected organization and organization list. HTTP 403 is treated as a permission denial and does not sign the user out.
- Sign out clears the local in-memory session only. It does not terminate the identity-provider session.

These paths are tested with synthetic PostgreSQL fixtures and development-only API routes. They are not production account infrastructure.

## Organization and roles

- A person authenticates as an individual identity; organizations and client workspaces are separate authorization objects.
- A user may belong to multiple organizations. Workspace switching changes only the requested organization; the backend independently checks active membership and permissions on every protected request.
- The current role model is owner, admin, reviewer, preparer and viewer. The backend permission map is authoritative; frontend visibility is only a usability aid.
- The server derives the actor from the verified issuer+subject mapping. Never trust a browser-supplied user ID, role, organization ID or client ID as proof of access.
- Membership suspension/revocation must deny the next protected request and must be rechecked by background jobs and file-download handlers.

## Session and token behavior

- Access tokens are verified server-side on every protected request. The frontend does not decode token claims to make authorization decisions.
- A 401 response causes local session state to be cleared so stale credentials are not repeatedly used. A 403 response remains a permission error; it does not imply that the identity session is invalid.
- The current browser does not implement refresh-token rotation or silent renewal. When a token expires, the user must authenticate again.
- The current local sign-out does not call an identity-provider end-session endpoint and does not revoke a provider session.
- Never store access/refresh tokens in localStorage, URLs, analytics or logs. Never log passwords, authorization headers, cookies or reset tokens.

## Not implemented / production blockers

- A production identity provider, exact production redirect allowlist, key-rotation operations and monitored JWKS configuration.
- Account registration/invitations, email verification, password login, Google provider configuration, password recovery and support workflows.
- Refresh-token rotation, reuse detection, idle/absolute expiry, provider logout and administrative session revocation.
- Production browser-session architecture review, including same-origin cookie/CSRF alternatives where appropriate.
- Production database roles, provider provisioning, migrations, RLS review and operational access controls.
- Complete access-revocation tests across every route, export, download and asynchronous job in the actual production connection path.

Do not infer that email/password or Google sign-in is available merely because the OIDC foundation exists. Do not place an OIDC client secret in Vite variables or any frontend bundle.

## Required release tests

- Invalid signature, unsigned token, unsupported algorithm, unknown key, wrong issuer/audience, expired token, future not-before, missing/empty subject and JWKS outage all fail closed.
- OAuth state and PKCE verification reject missing, mismatched or replayed callback values.
- 401 invalidates local session state; 403 preserves the identity session and displays an authorization error.
- Revoked membership denies the next protected request.
- Cross-tenant access is denied for every read, mutation, search, count, export, pagination and background operation.
- Session expiry, logout, refresh/revocation and provider account recovery are tested after the production provider is selected.
- No credentials or taxpayer data appear in logs, URLs, analytics or error responses.

## Current truth

Finance Helper has an integrated, development-only OIDC token-verification and tenant-authorization path, plus persistent workflow APIs and UI tested with synthetic PostgreSQL data. It does not yet have a selected production identity provider or complete customer account lifecycle. All persistence routes remain disabled outside explicit development mode. Use synthetic data only; do not onboard customers or upload real business/tax records.

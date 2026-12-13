# Session Expiry and Revocation Handling

- Status: **implemented in development frontend; synthetic tests**
- Scope: local browser-session handling for protected Finance Helper API responses
- Security boundary: server-side token verification and authorization remain authoritative

## Behavior

- Both identity-scoped and organization-scoped API client helpers inspect failed HTTP responses.
- An OAuth error callback clears the temporary PKCE state and verifier before showing a generic sign-in failure. Invalid state or a missing verifier also stops the callback before any token exchange and clears the temporary values.
- An HTTP 401 dispatches the shared `finance-helper:session-invalid` browser event.
- The authentication provider listens for that event and clears the in-memory access token, selected organization and organization list.
- The provider shows a clear message asking the user to sign in again.
- HTTP 403 does not dispatch session invalidation. It remains an authorization/permission error and does not unnecessarily sign the user out.
- Access tokens remain in React memory; no token is copied to localStorage or sessionStorage by this change.

## Why the distinction matters

A 401 means the API did not accept the presented authentication for the request. Keeping the stale token active would cause repeated failures and leave the interface appearing authenticated when it is not. A 403 means the request was authenticated but the requested action was not authorized; clearing the identity session would be misleading and disruptive.

The browser event is a user-experience response only. It is not a security control and does not replace backend verification, membership checks, role permissions, database tenant constraints or RLS.

## Validation

Frontend API tests cover:
- A protected tenant-scoped request returning 401 emits exactly one invalid-session event.
- A subsequent 403 does not emit another invalid-session event.
- An identity-scoped organization request returning 401 also emits the event.
- Existing API error tests continue to verify that HTTP status and server messages are preserved.
- OIDC callback tests cover provider-declared errors, mismatched state and missing PKCE verifier, including URL cleanup and proof that invalid callbacks do not begin token exchange.

## Remaining session work

- Select and configure the production identity provider.
- Implement provider-supported refresh/renewal or a deliberate re-authentication policy.
- Implement provider end-session/logout and administrative session revocation.
- Test revocation and expiry across every protected route, export, download and asynchronous job.
- Verify browser behavior for network loss, provider outage, multiple tabs and simultaneous in-flight requests.
- Complete independent review of OAuth callback, token lifetime, redirect allowlists and production session architecture.

This implementation improves local state consistency but does not provide refresh-token rotation, provider logout or production session management.

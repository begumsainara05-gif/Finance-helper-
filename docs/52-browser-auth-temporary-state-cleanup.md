# Browser Authentication Temporary-State Cleanup

- Status: **implemented in development frontend; synthetic browser tests**
- Scope: remove transient OAuth state and PKCE verifier whenever the local authentication flow is invalidated or abandoned.

## Cleanup guarantees

- OAuth provider error callbacks remove both temporary values.
- Invalid/mismatched callback state and missing verifier are rejected before token exchange and remove both values.
- HTTP 401 session invalidation removes both values while clearing in-memory access and workspace state.
- Explicit local sign-out removes both values and clears in-memory access and workspace state.
- A failed sign-in initiation removes temporary values if discovery, crypto preparation or redirect initiation throws.
- Access tokens are not persisted by this change.

## Regression coverage

Synthetic tests cover provider errors, invalid callback state, missing verifier, no token exchange for invalid callbacks, 401 cleanup and explicit sign-out cleanup. Existing CI also exercises frontend build, browser smoke, backend and PostgreSQL integration suites.

## Production boundary

This is client-side hygiene, not provider-side logout or token revocation. Production still requires a configured identity provider, redirect URI allowlists, provider logout/revocation design, account recovery, key rotation/monitoring and independent security review.

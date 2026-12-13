# OIDC Callback Failure Hardening

- Status: **implemented in development frontend; synthetic browser tests**
- Scope: cleanup and fail-closed handling for browser authorization-code callbacks
- Security boundary: this does not replace server-side token signature, issuer, audience, expiry or authorization checks

## Callback behavior

- A provider-declared OAuth error clears the temporary PKCE state and verifier before showing a generic sign-in failure.
- A callback with a missing/mismatched state or missing verifier is rejected before the token endpoint is contacted.
- Temporary callback values are removed before token exchange begins.
- The callback query string is removed from browser history after it is inspected.
- Access tokens remain in React memory; this change does not add persistent token storage.

## Regression coverage

Synthetic browser tests cover provider cancellation/error, mismatched state, missing verifier, cleanup of temporary PKCE values, query-string cleanup and the absence of token exchange for an invalid callback.

## Remaining production review

The identity provider, redirect allowlists, provider-specific logout/revocation, key rotation and monitoring, token lifetime, account recovery and independent OAuth threat-model review remain release blockers. These tests are not a penetration test or production approval.


## Related cleanup follow-up

See [Browser Authentication Temporary-State Cleanup](52-browser-auth-temporary-state-cleanup.md) for cleanup on session invalidation, sign-out and failed sign-in initiation.

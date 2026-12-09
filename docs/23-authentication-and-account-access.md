# Authentication, Accounts and Organization Access

- Status: **Identity verification foundation in development; provider and account lifecycle not selected**
- Date: 2026-12-10
- Data boundary: synthetic development only; no live identity provider, customer account, email delivery or taxpayer data

## Product decision

Finance Helper must require an authenticated account before any real organization, client, invoice, tax, reconciliation, export or file data can be accessed. A login page is necessary but is not itself a security boundary. The backend must verify identity and authorize every request.

### Account entry points

1. **Create account with email** — email address, password and verified-email challenge. Passwords must be handled only by a vetted identity provider or a reviewed password-hashing implementation; never store plaintext or reversible passwords in Finance Helper.
2. **Continue with Google** — OpenID Connect Authorization Code flow with PKCE, exact redirect URI allowlists, state and nonce validation, issuer/audience/signature validation and verified email semantics. Do not implement an implicit flow or collect a Google password.
3. **Sign in** — email/password and Google identity, with generic error messages that do not reveal whether an email is registered.
4. **Password recovery** — provider-managed, expiring, single-use reset flow; do not send passwords by email.
5. **Email verification** — require verification before creating or joining a workspace or accessing sensitive workflows, subject to provider capability and policy.
6. **Sign out and session management** — revoke the current session; allow users/admins to revoke other sessions and respond to compromised accounts.

The sign-in screen should offer clear links between Sign in and Create account, accessible labels, keyboard support, loading/error states, privacy notice and a visible explanation that customer data is protected by organization-level permissions. Do not imply Google sign-in or email delivery works until the provider integration is live and tested.

## Organization and roles

- A person authenticates as an individual identity; organizations and client workspaces are separate authorization objects.
- A user may belong to more than one organization. Workspace switching must request an organization identifier, then the backend independently verifies active membership and permissions.
- Initial role proposal:
  - **Owner:** organization settings, billing (future), invitations, membership and all authorized client data.
  - **Admin:** member/client management and operational settings, excluding ownership transfer or sensitive billing actions.
  - **Reviewer:** review reconciliations, exceptions, comments and exports within assigned client scope.
  - **Preparer:** upload/prepare records and resolve assigned workflow items within granted client scope.
  - **Viewer:** read-only access explicitly granted for selected client scope.
- Roles are server-side records. Never trust a role, organization ID, client ID or permission sent by the browser or embedded in an unverified token.
- Invitations must be single-use, expiring, bound to an organization and intended email, and accepted only after the invitee verifies control of that email.
- Membership suspension/revocation must take effect on the next protected request and be rechecked for background jobs and downloads.

## Session and token model

- Use a selected, maintained identity provider for credential storage, email verification, Google OIDC, password reset and refresh-session lifecycle where possible.
- API access tokens must be short-lived and verified server-side against a pinned issuer, API audience, explicit algorithm allowlist and trusted JWKS endpoint. Validate signature, issuer, audience, expiry, not-before and subject.
- Refresh sessions must be provider-managed or use secure rotation, reuse detection, revocation, idle/absolute expiry and logout semantics.
- Browser session design must choose cookie/token handling together. Prefer Secure, HttpOnly, appropriately SameSite cookies when using a same-origin backend; implement CSRF protection for cookie-authenticated state-changing requests. If a provider's SDK requires another supported flow, document the threat model and secure storage choice before implementation.
- Never store access/refresh tokens in localStorage, URLs, analytics or logs. Never log passwords, authorization headers, cookies or reset tokens.
- Google OAuth must not be treated as organization membership. A Google identity only proves an authenticated person; workspace authorization remains a separate check.

## Backend identity foundation

The current feature branch adds a provider-neutral access-token verifier:
- Configured trusted JWKS URL, issuer and API audience are required; absent configuration returns 503 rather than silently accepting a request.
- HTTPS is required for remote JWKS configuration.
- Only RS256 and ES256 are accepted; token signature, issuer, audience, expiry, not-before and non-empty subject are checked.
- The API returns only an authentication boolean from the protected session-check endpoint; provider subject and untrusted organization/role claims are not returned.
- The verifier does **not** map provider subjects to internal users, check email verification, check organization membership, issue tokens, create accounts, implement Google OAuth, manage refresh tokens or protect reconciliation endpoints.
- No identity provider has been selected. The implementation is an integration foundation and must be reviewed against the chosen provider's official access-token format before production use.

## Release-blocking tests

- Invalid signature, unsigned token, unsupported algorithm, unknown key, wrong issuer/audience, expired token, future not-before, missing/empty subject and JWKS outage all fail closed.
- Google OAuth state, nonce, PKCE, redirect URI and issuer checks are tested, including replay and redirect manipulation.
- Email verification and password reset are expiring, single-use and non-enumerating.
- Refresh-token rotation, reuse detection, logout, session revocation and account recovery are tested.
- Browser session cookies and CSRF controls are tested in the deployed same-site/origin architecture.
- Organization membership and every role/client scope are tested on every API operation, export, file download and background job.
- Changing client-supplied user, organization, role or client identifiers never changes authorization.
- Revoked membership/session denies the next protected request.
- Audit events record server-derived actor and organization; no credential or token is logged.
- Cross-tenant negative tests pass through the actual FastAPI and database connection path.

## Current truth

As of 2026-12-10, Finance Helper does not yet provide user registration, email delivery, password login, Google sign-in, password reset, refresh-token sessions, internal-user mapping, organization membership authorization or a protected persistent business workflow. The new access-token verification endpoint is a narrow development foundation only. The existing reconciliation preview remains development-only and synthetic-data-only. Do not onboard customers or upload real business/tax records.

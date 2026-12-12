# Supabase Auth configuration for the FastAPI backend

Status: configuration support and synthetic tests only. No project credentials or live provider calls are included.

## Backend environment

Set only these non-secret values in the backend runtime's private environment:

```dotenv
FINANCE_HELPER_SUPABASE_URL=https://<project-ref>.supabase.co
FINANCE_HELPER_SUPABASE_AUDIENCE=authenticated
```

The API derives and pins the Supabase Auth values:

- Issuer: `https://<project-ref>.supabase.co/auth/v1`
- Asymmetric signing-key discovery: `https://<project-ref>.supabase.co/auth/v1/.well-known/jwks.json`
- Default audience: `authenticated`

These are the documented Supabase Auth issuer, JWKS endpoint and standard access-token audience. If the project uses a custom domain or custom audience, set the exact values deliberately and verify them against the project's OIDC discovery document and a synthetic test account before enabling login. The explicit generic OIDC variables `FINANCE_HELPER_AUTH_JWKS_URL`, `FINANCE_HELPER_AUTH_ISSUER` and `FINANCE_HELPER_AUTH_AUDIENCE` take precedence; partial generic configuration fails closed and does not mix with Supabase-derived settings.

## Important signing-key condition

The current verifier accepts asymmetric `RS256` and `ES256` signing algorithms and verifies tokens against JWKS. Supabase documents that the JWKS endpoint may not return keys when a project is still using a shared-secret signing key. Before testing login, confirm that the project uses an asymmetric signing key and that the returned JWKS contains the matching public key. Do not copy the JWT signing secret into the backend as a shortcut.

The verifier pins issuer and audience, requires expiry/issued-at/subject claims, rejects unsupported JWT headers and does not trust email, role or organization claims for tenant authorization. It only establishes a verified external identity. The internal identity mapping and active membership are resolved separately by the FastAPI backend.

## Never put these in frontend variables or Git

- Database connection string/password
- Supabase secret key or legacy service-role key
- JWT signing secret/private key
- Any privileged database credential

The browser must never receive the backend database DSN or a privileged Supabase key. FastAPI remains the sole business API boundary.

## Verification gates before login is enabled

1. Confirm the exact project URL and issuer from the Mumbai project's Auth/OIDC configuration.
2. Confirm asymmetric signing and retrieve the public JWKS endpoint.
3. Create only synthetic test accounts.
4. Test valid, expired, wrong-issuer, wrong-audience, unknown-key and revoked-token behavior.
5. Verify the exact `(issuer, subject)` mapping and ensure no email-based account linking.
6. Verify current active membership and role on every protected request.
7. Confirm logout revocation behavior with the configured shared revocation store. The in-memory development store is not suitable for multiple production API instances.

A passing local PostgreSQL CI run does not prove the live Supabase project's signing configuration, database grants, pooler behavior, backup settings or data residency. No SQL migrations should be applied until the separate provider-role and schema migration review is complete.

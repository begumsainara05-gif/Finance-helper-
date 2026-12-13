# Provider Identity Mapping — Synthetic Schema Proof of Concept

- Status: **Experimental POC only; not an application integration**
- Date: 2026-12-10
- Depends on: `docs/23-authentication-and-account-access.md`, `docs/17-auth-database-architecture-decision.md`
- Data: fabricated identities only

## Why issuer + subject

An OIDC subject (`sub`) is only unique within its issuer. The same subject string from two different identity providers must not be assumed to represent the same person. Conversely, one internal Finance Helper user may intentionally link more than one verified provider identity.

The POC therefore models:
- `users`: internal Finance Helper user IDs.
- `external_identities`: provider identity links with `issuer`, `subject`, and `user_id`.
- Unique `(issuer, subject)`: one external identity can resolve to only one internal user.
- Multiple external identity rows may reference one internal user.
- No email-based automatic linking.

## Request resolution contract

1. Verify the access token cryptographically using the configured trusted issuer, audience, JWKS and allowed algorithms.
2. Read `iss` and `sub` only from the verified token claims. Do not accept them from request body, query string or browser state.
3. Resolve exactly one internal user using the pair `(issuer, subject)`.
4. If no mapping exists, deny access or start a separately designed account-provisioning flow. Do not silently create/link accounts based only on matching email.
5. Verify the user's active membership in the requested organization and role before tenant data access.
6. Establish transaction-local tenant context and use the production-style restricted database role; every business query remains explicitly tenant-scoped.
7. Recheck membership for exports, downloads and background jobs. Revocation must deny the next protected operation.

## Account linking

Linking Google and email identities to an existing internal user is a separate sensitive operation. It must require a recently authenticated session, proof of control of the new identity, state/nonce/PKCE protections where applicable, clear user confirmation, audit history, and conflict handling. Email equality alone is not proof that two provider identities belong to the same account.

## POC contents

- `database/poc/007_provider_identity_mapping.sql` replaces the single-provider subject field in the disposable POC with an issuer-scoped external identity table.
- `database/poc/008_provider_identity_mapping_assertions.sql` tests multiple issuers for one user, uniqueness of issuer+subject, and foreign-key enforcement.
- CI runs these scripts after the base synthetic schema and tenant RLS assertions.

## Explicit limitations

This does not add an application user model, FastAPI database connection, identity lookup endpoint, session, account registration, Google sign-in, email/password authentication, invitation flow, organization membership endpoint, or authorization middleware. It is not a production migration. No provider is selected and no real identity or taxpayer data may be used.

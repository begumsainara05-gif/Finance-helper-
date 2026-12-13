# Server-side identity and membership lookup foundation

- Status: **synthetic PostgreSQL POC and provider-neutral repository layer; not connected to live authentication or business routes**
- Data: fabricated users, issuer/subject pairs, organizations and memberships only
- Depends on PR #7 token verification, PR #8 identity schema POC, PR #9 role POC, PR #10 pool foundation and PR #11 async pool integration

## Trust flow

1. The FastAPI token verifier validates signature, allowed algorithm, issuer, API audience, expiry, not-before and non-empty subject.
2. Only its `VerifiedIdentity` value is accepted by the identity repository.
3. A dedicated non-login, non-superuser, non-BYPASSRLS role resolves the exact `(issuer, subject)` pair under transaction-local verified-claim settings.
4. The resolver role can list only active memberships for the server-resolved internal user and read organization names only where such an active membership exists.
5. The ordinary application role has no access to the global external-identity table and cannot use the resolver's RLS policies.

## Database controls

- `011_identity_resolver_role.sql` creates `finance_helper_identity_resolver` with no login, superuser, database/role creation or RLS bypass.
- RLS is enabled and forced on `external_identities`; identity rows are visible only when issuer and subject match transaction-local values.
- The resolver can read only active memberships belonging to `app.current_user_id`, and corresponding organization names.
- The resolver has SELECT-only grants on the three lookup tables and no access to client, import, reconciliation or exception tables.
- `012_identity_resolver_assertions.sql` checks exact identity scope, wrong-issuer denial, revoked-membership exclusion and separation from the application role.

## Python repository

`backend/app/auth/repository.py` exposes:
- `resolve_internal_user_id(pool, VerifiedIdentity)`
- `list_active_memberships(pool, internal_user_id=...)`
- `get_active_membership(pool, internal_user_id=..., organization_id=...)`

The repository never accepts user IDs or provider claims as proof of identity. Internal user IDs must be server-resolved UUIDs. The issuer+subject pair is bound as SQL parameters and transaction-local settings.

## Important remaining gates

- No identity provider is selected or connected. No signup, email verification, Google OAuth, refresh/revocation, invitation or account-linking flow exists.
- The database login principal used by a real deployment must be explicitly granted membership in the restricted non-login resolver and application roles, then tested with the actual provider's pooler. This PR does not create that login principal or credentials.
- The functions are repository primitives, not route authorization. A protected operation must re-check current membership and permission in the same database transaction as its read/write; do not rely on a separate earlier membership-list response.
- The existing reconciliation preview routes remain stateless development-only previews and are not protected by this work.
- No production schema migration, database, provider, credential, deployment, paid resource or real taxpayer data is involved.

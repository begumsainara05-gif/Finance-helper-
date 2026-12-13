# Verified Organization and Member Directory POC

- Status: **development-only synthetic-data integration**
- Depends on: verified OIDC access tokens, issuer/subject identity mapping, restricted PostgreSQL identity resolver and owner/admin role checks.

## Organization discovery

- `GET /api/v1/auth/organizations` resolves the verified issuer+subject to an internal user and lists only that user's active organization memberships.
- The browser no longer asks users to paste an organization UUID.
- A single active organization is selected automatically; multiple organizations require an explicit workspace selection.
- Tenant APIs continue to receive the selected organization ID, and every protected route independently rechecks active membership and its required permission.

## Member directory

- `GET /api/v1/auth/organizations/{organization_id}/members` lists active member IDs and roles only for an active owner/admin in the requested organization.
- A new resolver RLS policy permits organization-scoped active-member visibility only when the transaction-local internal user is an active owner/admin. Other resolver queries retain self-only membership visibility.
- The endpoint does not return email addresses, provider subjects, or unverified profile claims.
- The current `users` table has no display-name/profile fields. The UI therefore labels choices by role and a shortened internal UUID; it does not claim these are people's names.
- Assignment continues to recheck the target's active organization membership in the authorized tenant transaction.

## Security and operational boundaries

- The API requires a cryptographically verified access token; browser-supplied subject IDs are never accepted for account resolution.
- The organization list is derived from the resolved internal account, not from a client-supplied organization list.
- Member enumeration is restricted twice: route-level active owner/admin validation and resolver-role RLS policy.
- The member-directory RLS policy is added in `database/poc/017_organization_member_directory.sql`; its assertions prove owner visibility and reviewer self-only visibility using synthetic fixtures.
- All endpoints and schema remain development-only. The POC does not provision an identity provider, create accounts, implement invitations, or supply production migration/deployment readiness.
- No real taxpayer, customer, or employee data should be used.

## Validation

CI runs the new SQL migration and assertions plus integration tests for verified organization discovery, unmapped identities, owner/admin member enumeration and reviewer denial. Frontend tests cover the API headers and assignment picker. A green CI run validates these synthetic POC paths only.

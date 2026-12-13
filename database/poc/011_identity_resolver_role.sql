-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Run after 007_provider_identity_mapping.sql and before 012 assertions.
-- This role is a restricted lookup role, not a login or a BYPASSRLS role.

DO $$
BEGIN
    CREATE ROLE finance_helper_identity_resolver
        NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
        NOINHERIT NOREPLICATION NOBYPASSRLS;
EXCEPTION WHEN duplicate_object THEN
    ALTER ROLE finance_helper_identity_resolver
        NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
        NOINHERIT NOREPLICATION NOBYPASSRLS;
END $$;

GRANT USAGE ON SCHEMA finance_helper_poc TO finance_helper_identity_resolver;

-- Identity lookup is scoped to the issuer+subject supplied by verified
-- server-side token validation in the same transaction.
ALTER TABLE finance_helper_poc.external_identities ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_helper_poc.external_identities FORCE ROW LEVEL SECURITY;
CREATE POLICY verified_external_identity_lookup
    ON finance_helper_poc.external_identities
    FOR SELECT TO finance_helper_identity_resolver
    USING (
        issuer = NULLIF(current_setting('app.verified_issuer', true), '')
        AND subject = NULLIF(current_setting('app.verified_subject', true), '')
    );

-- The resolver may see only active memberships belonging to the internal
-- user ID resolved from the verified external identity.
CREATE POLICY resolver_active_memberships
    ON finance_helper_poc.memberships
    FOR SELECT TO finance_helper_identity_resolver
    USING (
        user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        AND status = 'active'
    );

-- Organization names are visible only where the resolver can see an active
-- membership for the current internal user.
CREATE POLICY resolver_member_organizations
    ON finance_helper_poc.organizations
    FOR SELECT TO finance_helper_identity_resolver
    USING (
        EXISTS (
            SELECT 1
            FROM finance_helper_poc.memberships AS membership
            WHERE membership.organization_id = organizations.id
              AND membership.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
              AND membership.status = 'active'
        )
    );

GRANT SELECT ON finance_helper_poc.external_identities,
    finance_helper_poc.memberships,
    finance_helper_poc.organizations
TO finance_helper_identity_resolver;

-- The resolver role receives no write privileges and no access to tenant
-- business tables. The regular application role receives no identity-table
-- access; it must never resolve identities from browser-supplied values.
REVOKE ALL ON finance_helper_poc.external_identities FROM finance_helper_app;
REVOKE ALL ON finance_helper_poc.external_identities FROM PUBLIC;

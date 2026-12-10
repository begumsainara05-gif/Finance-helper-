-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Adds a narrow resolver capability for owner/admin member-directory reads.
-- Existing resolver membership visibility remains self-only for all other users.

CREATE OR REPLACE FUNCTION finance_helper_poc.can_list_active_org_members()
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM finance_helper_poc.memberships AS requester
        WHERE requester.organization_id =
              NULLIF(current_setting('app.current_organization_id', true), '')::uuid
          AND requester.user_id =
              NULLIF(current_setting('app.current_user_id', true), '')::uuid
          AND requester.status = 'active'
          AND requester.role IN ('owner', 'admin')
    );
$$;

REVOKE ALL ON FUNCTION finance_helper_poc.can_list_active_org_members() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.can_list_active_org_members()
    TO finance_helper_identity_resolver;

CREATE POLICY resolver_admin_active_org_members
    ON finance_helper_poc.memberships
    FOR SELECT TO finance_helper_identity_resolver
    USING (
        organization_id =
            NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND status = 'active'
        AND finance_helper_poc.can_list_active_org_members()
    );

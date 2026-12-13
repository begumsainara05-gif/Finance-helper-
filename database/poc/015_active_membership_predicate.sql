-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Run after 013/014. Provides a narrow, lock-protected membership predicate
-- without broadening the application's self-only membership SELECT policy.

CREATE OR REPLACE FUNCTION finance_helper_poc.is_active_org_member(target_user_id UUID)
RETURNS BOOLEAN
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    member_found BOOLEAN;
    current_org UUID;
BEGIN
    current_org := NULLIF(current_setting('app.current_organization_id', true), '')::uuid;
    IF current_org IS NULL OR target_user_id IS NULL THEN
        RETURN FALSE;
    END IF;
    -- Assignment callers must hold the server-selected exception-review permission.
    IF NOT finance_helper_poc.has_permission('exceptions.review') THEN
        RETURN FALSE;
    END IF;

    SELECT TRUE
      INTO member_found
      FROM finance_helper_poc.memberships
     WHERE organization_id = current_org
       AND user_id = target_user_id
       AND status = 'active'
     FOR KEY SHARE;

    RETURN COALESCE(member_found, FALSE);
END;
$$;

REVOKE ALL ON FUNCTION finance_helper_poc.is_active_org_member(UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.is_active_org_member(UUID) TO finance_helper_app;

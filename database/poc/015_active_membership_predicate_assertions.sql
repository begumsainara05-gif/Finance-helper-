-- Synthetic-only assertions for the narrow active-membership predicate.
BEGIN;
INSERT INTO finance_helper_poc.organizations (id, name)
VALUES ('81000000-0000-4000-8000-000000000001', 'Active Member Function Org')
ON CONFLICT (id) DO NOTHING;
INSERT INTO finance_helper_poc.users (id)
VALUES ('82000000-0000-4000-8000-000000000001'),
       ('82000000-0000-4000-8000-000000000002'),
       ('82000000-0000-4000-8000-000000000003'),
       ('82000000-0000-4000-8000-000000000004'),
       ('82000000-0000-4000-8000-000000000005')
ON CONFLICT (id) DO NOTHING;
INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role, status)
VALUES ('81000000-0000-4000-8000-000000000001',
        '82000000-0000-4000-8000-000000000001', 'owner', 'active'),
       ('81000000-0000-4000-8000-000000000001',
        '82000000-0000-4000-8000-000000000002', 'reviewer', 'revoked'),
       ('81000000-0000-4000-8000-000000000001',
        '82000000-0000-4000-8000-000000000003', 'reviewer', 'active'),
       ('81000000-0000-4000-8000-000000000001',
        '82000000-0000-4000-8000-000000000005', 'preparer', 'active')
ON CONFLICT (organization_id, user_id)
DO UPDATE SET status = EXCLUDED.status, role = EXCLUDED.role;

SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '82000000-0000-4000-8000-000000000001', true);
SELECT set_config('app.current_organization_id', '81000000-0000-4000-8000-000000000001', true);

DO $$
BEGIN
    IF NOT finance_helper_poc.is_active_org_member('82000000-0000-4000-8000-000000000001') THEN
        RAISE EXCEPTION 'active self membership should be visible to the predicate';
    END IF;
    IF finance_helper_poc.is_active_org_member('82000000-0000-4000-8000-000000000004') THEN
        RAISE EXCEPTION 'unmapped user must not be considered an active member';
    END IF;
    IF NOT finance_helper_poc.is_active_org_member('82000000-0000-4000-8000-000000000003') THEN
        RAISE EXCEPTION 'owner with exception-review permission should be able to validate an active assignee';
    END IF;
    IF finance_helper_poc.is_active_org_member('82000000-0000-4000-8000-000000000002') THEN
        RAISE EXCEPTION 'revoked membership must not be considered active';
    END IF;
    PERFORM set_config('app.current_user_id', '82000000-0000-4000-8000-000000000005', true);
    IF finance_helper_poc.is_active_org_member('82000000-0000-4000-8000-000000000003') THEN
        RAISE EXCEPTION 'preparer without exception-review permission must not query assignee membership';
    END IF;
    PERFORM set_config('app.current_user_id', '82000000-0000-4000-8000-000000000001', true);
    IF (SELECT count(*) FROM finance_helper_poc.memberships) <> 1 THEN
        RAISE EXCEPTION 'ordinary application role must retain self-only membership visibility';
    END IF;
END;
$$;
ROLLBACK;

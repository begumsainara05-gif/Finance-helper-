-- Synthetic RLS fixtures/assertions. Run as disposable database administrator.
INSERT INTO finance_helper_poc.organizations (id, name) VALUES
('11000000-0000-4000-8000-000000000001', 'RLS Synthetic Org A'),
('11000000-0000-4000-8000-000000000002', 'RLS Synthetic Org B');
INSERT INTO finance_helper_poc.users (id, identity_subject) VALUES
('12000000-0000-4000-8000-000000000001', 'synthetic-identity-user-a'),
('12000000-0000-4000-8000-000000000002', 'synthetic-identity-user-b');
INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role, status) VALUES
('11000000-0000-4000-8000-000000000001', '12000000-0000-4000-8000-000000000001', 'owner', 'active'),
('11000000-0000-4000-8000-000000000002', '12000000-0000-4000-8000-000000000002', 'owner', 'active');
INSERT INTO finance_helper_poc.clients (id, organization_id, display_name) VALUES
('13000000-0000-4000-8000-000000000001', '11000000-0000-4000-8000-000000000001', 'RLS Client A'),
('13000000-0000-4000-8000-000000000002', '11000000-0000-4000-8000-000000000002', 'RLS Client B');

BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000001', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
DECLARE visible_clients INTEGER; visible_orgs INTEGER; foreign_clients INTEGER;
BEGIN
    SELECT count(*) INTO visible_clients FROM finance_helper_poc.clients;
    SELECT count(*) INTO visible_orgs FROM finance_helper_poc.organizations;
    SELECT count(*) INTO foreign_clients FROM finance_helper_poc.clients
      WHERE id = '13000000-0000-4000-8000-000000000002';
    IF visible_clients <> 1 OR visible_orgs <> 1 OR foreign_clients <> 0 THEN
        RAISE EXCEPTION 'FAIL: tenant visibility mismatch';
    END IF;
    BEGIN
        INSERT INTO finance_helper_poc.clients (organization_id, display_name)
        VALUES ('11000000-0000-4000-8000-000000000002', 'Forbidden cross-tenant insert');
        RAISE EXCEPTION 'FAIL: cross-tenant insert was accepted';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: cross-tenant insert blocked by RLS';
    END;
    RAISE NOTICE 'PASS: active member sees only own organization and clients';
END $$;
COMMIT;

BEGIN;
SET LOCAL ROLE finance_helper_app;
DO $$
DECLARE visible_clients INTEGER;
BEGIN
    SELECT count(*) INTO visible_clients FROM finance_helper_poc.clients;
    IF visible_clients <> 0 THEN RAISE EXCEPTION 'FAIL: tenant context leaked across transactions'; END IF;
    RAISE NOTICE 'PASS: missing transaction-local context exposes no tenant rows';
END $$;
COMMIT;

BEGIN;
UPDATE finance_helper_poc.memberships SET status = 'revoked'
WHERE organization_id = '11000000-0000-4000-8000-000000000001'
  AND user_id = '12000000-0000-4000-8000-000000000001';
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000001', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
DECLARE visible_clients INTEGER;
BEGIN
    SELECT count(*) INTO visible_clients FROM finance_helper_poc.clients;
    IF visible_clients <> 0 THEN RAISE EXCEPTION 'FAIL: revoked membership retained access'; END IF;
    RAISE NOTICE 'PASS: revoked membership cannot read tenant rows';
END $$;
COMMIT;

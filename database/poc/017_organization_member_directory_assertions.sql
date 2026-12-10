-- Synthetic proof that the resolver member directory is owner/admin-only.
-- Run after 017_organization_member_directory.sql in disposable PostgreSQL.

BEGIN;
INSERT INTO finance_helper_poc.organizations (id, name)
VALUES ('17000000-0000-4000-8000-000000000001', 'Directory Assertion Org');
INSERT INTO finance_helper_poc.users (id)
VALUES
 ('17100000-0000-4000-8000-000000000001'),
 ('17100000-0000-4000-8000-000000000002'),
 ('17100000-0000-4000-8000-000000000003');
INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role, status)
VALUES
 ('17000000-0000-4000-8000-000000000001','17100000-0000-4000-8000-000000000001','owner','active'),
 ('17000000-0000-4000-8000-000000000001','17100000-0000-4000-8000-000000000002','reviewer','active'),
 ('17000000-0000-4000-8000-000000000001','17100000-0000-4000-8000-000000000003','admin','revoked');

SET LOCAL ROLE finance_helper_identity_resolver;
SELECT set_config('app.current_user_id','17100000-0000-4000-8000-000000000001',true);
SELECT set_config('app.current_organization_id','17000000-0000-4000-8000-000000000001',true);
DO $$
DECLARE visible_count INTEGER;
BEGIN
 SELECT count(*) INTO visible_count FROM finance_helper_poc.memberships
 WHERE organization_id='17000000-0000-4000-8000-000000000001';
 IF visible_count <> 2 THEN
   RAISE EXCEPTION 'FAIL: owner should see only the two active organization members';
 END IF;
END $$;

SELECT set_config('app.current_user_id','17100000-0000-4000-8000-000000000002',true);
DO $$
DECLARE visible_count INTEGER;
BEGIN
 SELECT count(*) INTO visible_count FROM finance_helper_poc.memberships
 WHERE organization_id='17000000-0000-4000-8000-000000000001';
 IF visible_count <> 1 THEN
   RAISE EXCEPTION 'FAIL: reviewer must retain self-only membership visibility';
 END IF;
END $$;
ROLLBACK;

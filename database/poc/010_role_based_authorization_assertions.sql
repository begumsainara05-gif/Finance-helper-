-- Synthetic role authorization fixtures/assertions.
-- Run after 001..004 and 009 in a disposable PostgreSQL database.
-- Uses fabricated records only.

INSERT INTO finance_helper_poc.users (id, identity_subject) VALUES
('12000000-0000-4000-8000-000000000003', 'synthetic-reviewer-user'),
('12000000-0000-4000-8000-000000000004', 'synthetic-preparer-user'),
('12000000-0000-4000-8000-000000000005', 'synthetic-viewer-user'),
('12000000-0000-4000-8000-000000000006', 'synthetic-owner-user'),
('12000000-0000-4000-8000-000000000007', 'synthetic-invalid-role-user');

INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role, status) VALUES
('11000000-0000-4000-8000-000000000001', '12000000-0000-4000-8000-000000000003', 'reviewer', 'active'),
('11000000-0000-4000-8000-000000000001', '12000000-0000-4000-8000-000000000004', 'preparer', 'active'),
('11000000-0000-4000-8000-000000000001', '12000000-0000-4000-8000-000000000005', 'viewer', 'active'),
('11000000-0000-4000-8000-000000000001', '12000000-0000-4000-8000-000000000006', 'owner', 'active');

INSERT INTO finance_helper_poc.reconciliation_runs
    (id, organization_id, client_id, idempotency_key, rules_version)
VALUES
('14000000-0000-4000-8000-000000000001',
 '11000000-0000-4000-8000-000000000001',
 '13000000-0000-4000-8000-000000000001',
 'role-poc-run-001', 'role-poc-v1');

INSERT INTO finance_helper_poc.exception_cases
    (id, organization_id, client_id, reconciliation_run_id, case_key)
VALUES
('15000000-0000-4000-8000-000000000001',
 '11000000-0000-4000-8000-000000000001',
 '13000000-0000-4000-8000-000000000001',
 '14000000-0000-4000-8000-000000000001',
 'role-poc-exception-001');

-- Viewer: read-only access to approved client/reconciliation/exception views.
BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000005', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
DECLARE visible_clients INTEGER; affected_rows INTEGER;
BEGIN
    SELECT count(*) INTO visible_clients FROM finance_helper_poc.clients;
    IF visible_clients <> 1 THEN RAISE EXCEPTION 'FAIL: viewer cannot read own organization client'; END IF;

    UPDATE finance_helper_poc.clients
       SET display_name = 'Viewer must not edit'
     WHERE id = '13000000-0000-4000-8000-000000000001';
    GET DIAGNOSTICS affected_rows = ROW_COUNT;
    IF affected_rows <> 0 THEN RAISE EXCEPTION 'FAIL: viewer updated client'; END IF;

    BEGIN
        INSERT INTO finance_helper_poc.import_jobs
            (organization_id, client_id, idempotency_key)
        VALUES
            ('11000000-0000-4000-8000-000000000001',
             '13000000-0000-4000-8000-000000000001',
             'viewer-forbidden-import');
        RAISE EXCEPTION 'FAIL: viewer created import';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: viewer cannot create imports';
    END;

    RAISE NOTICE 'PASS: viewer can read permitted tenant data but cannot edit clients';
END $$;
COMMIT;

-- Reviewer: may review exceptions, but cannot create imports or manage clients.
BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000003', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
DECLARE affected_rows INTEGER;
BEGIN
    UPDATE finance_helper_poc.exception_cases
       SET status = 'in_review'
     WHERE id = '15000000-0000-4000-8000-000000000001';
    GET DIAGNOSTICS affected_rows = ROW_COUNT;
    IF affected_rows <> 1 THEN RAISE EXCEPTION 'FAIL: reviewer could not review assigned exception'; END IF;

    UPDATE finance_helper_poc.clients
       SET display_name = 'Reviewer must not edit'
     WHERE id = '13000000-0000-4000-8000-000000000001';
    GET DIAGNOSTICS affected_rows = ROW_COUNT;
    IF affected_rows <> 0 THEN RAISE EXCEPTION 'FAIL: reviewer managed client'; END IF;

    BEGIN
        INSERT INTO finance_helper_poc.import_jobs
            (organization_id, client_id, idempotency_key)
        VALUES
            ('11000000-0000-4000-8000-000000000001',
             '13000000-0000-4000-8000-000000000001',
             'reviewer-forbidden-import');
        RAISE EXCEPTION 'FAIL: reviewer created import';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: reviewer cannot create imports';
    END;

    RAISE NOTICE 'PASS: reviewer can update exception cases only within permitted scope';
END $$;
COMMIT;

-- Preparer: may create imports and reconciliation runs, but cannot review exceptions.
BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000004', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
DECLARE affected_rows INTEGER;
BEGIN
    INSERT INTO finance_helper_poc.import_jobs
        (organization_id, client_id, idempotency_key)
    VALUES
        ('11000000-0000-4000-8000-000000000001',
         '13000000-0000-4000-8000-000000000001',
         'preparer-allowed-import');

    UPDATE finance_helper_poc.exception_cases
       SET status = 'resolved'
     WHERE id = '15000000-0000-4000-8000-000000000001';
    GET DIAGNOSTICS affected_rows = ROW_COUNT;
    IF affected_rows <> 0 THEN RAISE EXCEPTION 'FAIL: preparer reviewed exception'; END IF;

    RAISE NOTICE 'PASS: preparer can create imports but cannot review exceptions';
END $$;
COMMIT;

-- Owner: can manage organization membership policy and tenant records.
BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000006', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
DECLARE can_manage_members BOOLEAN; affected_rows INTEGER;
BEGIN
    SELECT finance_helper_poc.has_permission('org.members.manage') INTO can_manage_members;
    IF NOT can_manage_members THEN RAISE EXCEPTION 'FAIL: owner lacks membership-management permission'; END IF;

    UPDATE finance_helper_poc.clients
       SET display_name = 'Owner update allowed'
     WHERE id = '13000000-0000-4000-8000-000000000001';
    GET DIAGNOSTICS affected_rows = ROW_COUNT;
    IF affected_rows <> 1 THEN RAISE EXCEPTION 'FAIL: owner cannot manage client'; END IF;

    RAISE NOTICE 'PASS: owner has organization-management and tenant-management permissions';
END $$;
COMMIT;

-- Invalid role labels must be rejected by the membership constraint.
DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role)
        VALUES (
            '11000000-0000-4000-8000-000000000001',
            '12000000-0000-4000-8000-000000000007',
            'superuser'
        );
        RAISE EXCEPTION 'FAIL: unrecognized role label was accepted';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: unrecognized role label is rejected';
    END;
END $$;

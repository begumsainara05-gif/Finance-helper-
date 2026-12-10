-- Synthetic durable-workflow and append-only audit assertions.
-- Run after 013_durable_workflow_schema.sql as disposable database administrator.
-- No real customer/taxpayer records or file bytes are used.

INSERT INTO finance_helper_poc.source_files
    (id, organization_id, client_id, storage_key, content_sha256, byte_size, detected_content_type)
VALUES
('16000000-0000-4000-8000-000000000001',
 '11000000-0000-4000-8000-000000000001',
 '13000000-0000-4000-8000-000000000001',
 'synthetic/quarantine/file-a',
 repeat('a', 64), 128, 'text/csv');

INSERT INTO finance_helper_poc.import_jobs
    (id, organization_id, client_id, idempotency_key, source_file_id)
VALUES
('30000000-0000-4000-8000-000000000002',
 '11000000-0000-4000-8000-000000000001',
 '13000000-0000-4000-8000-000000000001',
 'workflow-import-001',
 '16000000-0000-4000-8000-000000000001');

INSERT INTO finance_helper_poc.source_records
    (id, organization_id, client_id, import_job_id, source_row_number)
VALUES
('18000000-0000-4000-8000-000000000001',
 '11000000-0000-4000-8000-000000000001',
 '13000000-0000-4000-8000-000000000001',
 '30000000-0000-4000-8000-000000000002',
 2);

INSERT INTO finance_helper_poc.match_results
    (organization_id, client_id, reconciliation_run_id, result_key, classification, left_source_record_id)
VALUES
('11000000-0000-4000-8000-000000000001',
 '13000000-0000-4000-8000-000000000001',
 '14000000-0000-4000-8000-000000000001',
 'workflow-match-001',
 'missing_purchase_register',
 '18000000-0000-4000-8000-000000000001');

INSERT INTO finance_helper_poc.case_comments
    (organization_id, client_id, exception_case_id, author_user_id, body)
VALUES
('11000000-0000-4000-8000-000000000001',
 '13000000-0000-4000-8000-000000000001',
 '15000000-0000-4000-8000-000000000001',
 '12000000-0000-4000-8000-000000000006',
 'Synthetic review note');

INSERT INTO finance_helper_poc.exception_assignments
    (organization_id, client_id, exception_case_id, assigned_user_id, assigned_by_user_id)
VALUES
('11000000-0000-4000-8000-000000000001',
 '13000000-0000-4000-8000-000000000001',
 '15000000-0000-4000-8000-000000000001',
 '12000000-0000-4000-8000-000000000006',
 '12000000-0000-4000-8000-000000000006');

INSERT INTO finance_helper_poc.audit_events
    (organization_id, actor_user_id, event_type, entity_type, entity_id, event_data)
VALUES
('11000000-0000-4000-8000-000000000001',
 '12000000-0000-4000-8000-000000000006',
 'exception.status_changed', 'exception_case',
 '15000000-0000-4000-8000-000000000001',
 '{"from":"open","to":"in_review"}');

DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.source_files
            (organization_id, client_id, storage_key, content_sha256, byte_size, detected_content_type)
        VALUES
            ('11000000-0000-4000-8000-000000000001',
             '13000000-0000-4000-8000-000000000002',
             'synthetic/cross-tenant/file',
             repeat('b', 64), 128, 'text/csv');
        RAISE EXCEPTION 'FAIL: source file crossed organization boundary';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: source file cannot cross organization/client ownership';
    END;
END $$;

DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.case_comments
            (organization_id, client_id, exception_case_id, author_user_id, body)
        VALUES
            ('11000000-0000-4000-8000-000000000001',
             '13000000-0000-4000-8000-000000000001',
             '15000000-0000-4000-8000-000000000001',
             '12000000-0000-4000-8000-000000000007',
             'Synthetic invalid author');
        RAISE EXCEPTION 'FAIL: comment author without tenant membership was accepted';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: comment author must be an organization member';
    END;
END $$;

DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.audit_events
            (organization_id, actor_user_id, event_type, entity_type, entity_id)
        VALUES
            ('11000000-0000-4000-8000-000000000001',
             '12000000-0000-4000-8000-000000000007',
             'synthetic.event', 'client', 'not-a-real-id');
        RAISE EXCEPTION 'FAIL: audit actor without tenant membership was accepted';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: audit actor must belong to the organization';
    END;
END $$;

DO $$
BEGIN
    BEGIN
        UPDATE finance_helper_poc.audit_events
        SET event_data = '{"tampered":true}'
        WHERE event_type = 'exception.status_changed';
        RAISE EXCEPTION 'FAIL: audit event update was accepted';
    EXCEPTION WHEN SQLSTATE '55000' THEN
        RAISE NOTICE 'PASS: audit event updates are rejected by trigger';
    END;
END $$;

DO $$
BEGIN
    BEGIN
        DELETE FROM finance_helper_poc.audit_events
        WHERE event_type = 'exception.status_changed';
        RAISE EXCEPTION 'FAIL: audit event delete was accepted';
    EXCEPTION WHEN SQLSTATE '55000' THEN
        RAISE NOTICE 'PASS: audit event deletes are rejected by trigger';
    END;
END $$;

-- Owner can read audit events; viewer cannot see any audit event.
BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000006', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
DECLARE audit_count INTEGER;
BEGIN
    SELECT count(*) INTO audit_count FROM finance_helper_poc.audit_events;
    IF audit_count <> 1 THEN RAISE EXCEPTION 'FAIL: owner cannot read organization audit event'; END IF;
    RAISE NOTICE 'PASS: owner can read own organization audit events';
END $$;
COMMIT;

BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000005', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
DECLARE audit_count INTEGER;
BEGIN
    SELECT count(*) INTO audit_count FROM finance_helper_poc.audit_events;
    IF audit_count <> 0 THEN RAISE EXCEPTION 'FAIL: viewer can read restricted audit events'; END IF;
    RAISE NOTICE 'PASS: viewer cannot read restricted audit events';
END $$;
COMMIT;


-- Reviewer and preparer also cannot read restricted audit history.
BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000003', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $reviewer$
DECLARE audit_count INTEGER;
BEGIN
    SELECT count(*) INTO audit_count FROM finance_helper_poc.audit_events;
    IF audit_count <> 0 THEN RAISE EXCEPTION 'FAIL: reviewer can read restricted audit events'; END IF;
    RAISE NOTICE 'PASS: reviewer cannot read restricted audit events';
END $reviewer$;
COMMIT;

BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000004', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $preparer$
DECLARE audit_count INTEGER;
BEGIN
    SELECT count(*) INTO audit_count FROM finance_helper_poc.audit_events;
    IF audit_count <> 0 THEN RAISE EXCEPTION 'FAIL: preparer can read restricted audit events'; END IF;
    RAISE NOTICE 'PASS: preparer cannot read restricted audit events';
END $preparer$;
COMMIT;

-- Viewer cannot add review notes or assignments; RLS blocks both writes.
BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000005', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.case_comments
            (organization_id, client_id, exception_case_id, author_user_id, body)
        VALUES
            ('11000000-0000-4000-8000-000000000001',
             '13000000-0000-4000-8000-000000000001',
             '15000000-0000-4000-8000-000000000001',
             '12000000-0000-4000-8000-000000000005',
             'Viewer cannot create notes');
        RAISE EXCEPTION 'FAIL: viewer created a case comment';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: viewer cannot create case comments';
    END;
END $$;
COMMIT;

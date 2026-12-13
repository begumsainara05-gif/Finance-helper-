-- Synthetic review-workflow and audit assertions. Run as disposable DB administrator
-- after 001..006 in a disposable PostgreSQL database.
-- This script inserts fabricated rows only.

INSERT INTO finance_helper_poc.organizations (id, name) VALUES
('31000000-0000-4000-8000-000000000001', 'Workflow Synthetic Org C');
-- This script runs before 007 replaces identity_subject with external_identities.
INSERT INTO finance_helper_poc.users (id, identity_subject) VALUES
('32000000-0000-4000-8000-000000000001', 'workflow-synthetic-user-c');
INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role, status) VALUES
('31000000-0000-4000-8000-000000000001', '32000000-0000-4000-8000-000000000001', 'owner', 'active');
INSERT INTO finance_helper_poc.clients (id, organization_id, display_name) VALUES
('33000000-0000-4000-8000-000000000001', '31000000-0000-4000-8000-000000000001', 'Workflow Synthetic Client C');
INSERT INTO finance_helper_poc.reconciliation_runs
    (id, organization_id, client_id, idempotency_key, rules_version, status)
VALUES
('34000000-0000-4000-8000-000000000001',
 '31000000-0000-4000-8000-000000000001',
 '33000000-0000-4000-8000-000000000001',
 'workflow-run-c-001', 'synthetic-rules-v1', 'completed');
INSERT INTO finance_helper_poc.exception_cases
    (id, organization_id, client_id, reconciliation_run_id, case_key, status)
VALUES
('35000000-0000-4000-8000-000000000001',
 '31000000-0000-4000-8000-000000000001',
 '33000000-0000-4000-8000-000000000001',
 '34000000-0000-4000-8000-000000000001',
 'workflow-case-c-001', 'open');

-- A second tenant's valid run/case is used only for negative cross-tenant assertions.
INSERT INTO finance_helper_poc.reconciliation_runs
    (id, organization_id, client_id, idempotency_key, rules_version, status)
VALUES
('34000000-0000-4000-8000-000000000002',
 '11000000-0000-4000-8000-000000000002',
 '13000000-0000-4000-8000-000000000002',
 'workflow-run-b-001', 'synthetic-rules-v1', 'completed');
INSERT INTO finance_helper_poc.exception_cases
    (id, organization_id, client_id, reconciliation_run_id, case_key, status)
VALUES
('35000000-0000-4000-8000-000000000002',
 '11000000-0000-4000-8000-000000000002',
 '13000000-0000-4000-8000-000000000002',
 '34000000-0000-4000-8000-000000000002',
 'workflow-case-b-001', 'open');

BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '32000000-0000-4000-8000-000000000001', true);
SELECT set_config('app.current_organization_id', '31000000-0000-4000-8000-000000000001', true);

INSERT INTO finance_helper_poc.match_results
    (organization_id, client_id, reconciliation_run_id, result_key, category,
     rule_id, requires_manual_review, review_reason, explanation)
VALUES
    ('31000000-0000-4000-8000-000000000001',
     '33000000-0000-4000-8000-000000000001',
     '34000000-0000-4000-8000-000000000001',
     'synthetic-result-001', 'partial_match', 'synthetic-rule-001',
     TRUE, 'Synthetic review reason', 'Synthetic explanation');

INSERT INTO finance_helper_poc.case_comments
    (organization_id, client_id, exception_case_id, author_user_id, body)
VALUES
    ('31000000-0000-4000-8000-000000000001',
     '33000000-0000-4000-8000-000000000001',
     '35000000-0000-4000-8000-000000000001',
     '32000000-0000-4000-8000-000000000001',
     'Synthetic review comment');

INSERT INTO finance_helper_poc.exception_assignment_events
    (organization_id, client_id, exception_case_id, action, assignee_user_id, changed_by_user_id)
VALUES
    ('31000000-0000-4000-8000-000000000001',
     '33000000-0000-4000-8000-000000000001',
     '35000000-0000-4000-8000-000000000001',
     'assigned',
     '32000000-0000-4000-8000-000000000001',
     '32000000-0000-4000-8000-000000000001');

INSERT INTO finance_helper_poc.audit_events
    (organization_id, actor_user_id, event_type, entity_type, entity_id, payload)
VALUES
    ('31000000-0000-4000-8000-000000000001',
     '32000000-0000-4000-8000-000000000001',
     'exception.comment.created', 'case_comment',
     '35000000-0000-4000-8000-000000000001',
     '{"synthetic": true}'::jsonb);

DO $$
DECLARE match_count INTEGER; comment_count INTEGER; assignment_count INTEGER;
        audit_count INTEGER; foreign_count INTEGER;
BEGIN
    SELECT count(*) INTO match_count FROM finance_helper_poc.match_results;
    SELECT count(*) INTO comment_count FROM finance_helper_poc.case_comments;
    SELECT count(*) INTO assignment_count FROM finance_helper_poc.exception_assignment_events;
    SELECT count(*) INTO audit_count FROM finance_helper_poc.audit_events;
    SELECT count(*) INTO foreign_count FROM finance_helper_poc.match_results
      WHERE organization_id = '11000000-0000-4000-8000-000000000002';
    IF match_count <> 1 OR comment_count <> 1 OR assignment_count <> 1 OR audit_count <> 1 THEN
        RAISE EXCEPTION 'FAIL: workflow rows were not visible to their active tenant';
    END IF;
    IF foreign_count <> 0 THEN
        RAISE EXCEPTION 'FAIL: cross-tenant workflow rows became visible';
    END IF;
    RAISE NOTICE 'PASS: active tenant can read its own match, comment, assignment and audit rows only';

    BEGIN
        INSERT INTO finance_helper_poc.match_results
            (organization_id, client_id, reconciliation_run_id, result_key,
             category, rule_id, explanation)
        VALUES
            ('11000000-0000-4000-8000-000000000002',
             '13000000-0000-4000-8000-000000000002',
             '34000000-0000-4000-8000-000000000002',
             'forbidden-cross-tenant-result', 'needs_review',
             'synthetic-negative-test', 'Must be rejected');
        RAISE EXCEPTION 'FAIL: cross-tenant match-result insert was accepted';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: RLS blocks cross-tenant match-result insert';
    END;

    BEGIN
        INSERT INTO finance_helper_poc.case_comments
            (organization_id, client_id, exception_case_id, author_user_id, body)
        VALUES
            ('31000000-0000-4000-8000-000000000001',
             '33000000-0000-4000-8000-000000000001',
             '35000000-0000-4000-8000-000000000002',
             '32000000-0000-4000-8000-000000000001',
             'Must fail composite tenant/client reference');
        RAISE EXCEPTION 'FAIL: cross-tenant case reference was accepted';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: composite foreign key blocks cross-tenant case reference';
    END;

    BEGIN
        INSERT INTO finance_helper_poc.exception_assignment_events
            (organization_id, client_id, exception_case_id, action,
             assignee_user_id, changed_by_user_id)
        VALUES
            ('31000000-0000-4000-8000-000000000001',
             '33000000-0000-4000-8000-000000000001',
             '35000000-0000-4000-8000-000000000001',
             'assigned',
             '12000000-0000-4000-8000-000000000002',
             '32000000-0000-4000-8000-000000000001');
        RAISE EXCEPTION 'FAIL: cross-tenant assignee was accepted';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: assignment requires a same-organization membership';
    END;
END $$;

DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'match_results', 'case_comments', 'exception_assignment_events', 'audit_events'
    ]
    LOOP
        IF has_table_privilege(current_user, format('finance_helper_poc.%I', t), 'UPDATE')
           OR has_table_privilege(current_user, format('finance_helper_poc.%I', t), 'DELETE') THEN
            RAISE EXCEPTION 'FAIL: append-only table % exposes UPDATE or DELETE', t;
        END IF;
        IF NOT has_table_privilege(current_user, format('finance_helper_poc.%I', t), 'SELECT')
           OR NOT has_table_privilege(current_user, format('finance_helper_poc.%I', t), 'INSERT') THEN
            RAISE EXCEPTION 'FAIL: expected SELECT/INSERT privileges missing for %', t;
        END IF;
    END LOOP;
    RAISE NOTICE 'PASS: all workflow and audit tables are SELECT/INSERT only';
END $$;
COMMIT;

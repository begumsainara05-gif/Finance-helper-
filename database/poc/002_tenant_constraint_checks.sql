-- Run after 001_tenant_schema.sql in a disposable PostgreSQL database.
-- Uses fabricated UUIDs and labels only. Expected constraint failures are asserted.
BEGIN;

INSERT INTO finance_helper_poc.organizations (id, name) VALUES
('10000000-0000-4000-8000-000000000001', 'Synthetic Org A'),
('10000000-0000-4000-8000-000000000002', 'Synthetic Org B');

INSERT INTO finance_helper_poc.clients (id, organization_id, display_name) VALUES
('20000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001', 'Synthetic Client A'),
('20000000-0000-4000-8000-000000000002', '10000000-0000-4000-8000-000000000002', 'Synthetic Client B'),
('20000000-0000-4000-8000-000000000003', '10000000-0000-4000-8000-000000000001', 'Synthetic Client A2');

INSERT INTO finance_helper_poc.import_jobs
    (id, organization_id, client_id, idempotency_key)
VALUES
('30000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001',
 '20000000-0000-4000-8000-000000000001',
 'synthetic-import-a-001');

DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.import_jobs
            (organization_id, client_id, idempotency_key)
        VALUES
            ('10000000-0000-4000-8000-000000000001',
             '20000000-0000-4000-8000-000000000002',
             'cross-tenant-client-attempt');
        RAISE EXCEPTION 'FAIL: cross-tenant client reference was accepted';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: import job cannot reference another organization client';
    END;
END $$;

DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.import_jobs
            (organization_id, client_id, idempotency_key)
        VALUES
            ('10000000-0000-4000-8000-000000000001',
             '20000000-0000-4000-8000-000000000001',
             'synthetic-import-a-001');
        RAISE EXCEPTION 'FAIL: duplicate organization idempotency key was accepted';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'PASS: duplicate organization idempotency key is rejected';
    END;
END $$;

INSERT INTO finance_helper_poc.reconciliation_runs
    (id, organization_id, client_id, idempotency_key, rules_version)
VALUES
('40000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001',
 '20000000-0000-4000-8000-000000000001',
 'synthetic-run-a-001',
 'poc-v1');

DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.exception_cases
            (organization_id, client_id, reconciliation_run_id, case_key)
        VALUES
            ('10000000-0000-4000-8000-000000000001',
             '20000000-0000-4000-8000-000000000003',
             '40000000-0000-4000-8000-000000000001',
             'cross-client-run-attempt');
        RAISE EXCEPTION 'FAIL: exception case referenced another client run in the same organization';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: exception case cannot reference a run belonging to another client';
    END;
END $$;

DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.source_records
            (organization_id, client_id, import_job_id, source_row_number)
        VALUES
            ('10000000-0000-4000-8000-000000000001',
             '20000000-0000-4000-8000-000000000002',
             '30000000-0000-4000-8000-000000000001',
             1);
        RAISE EXCEPTION 'FAIL: source row crossed client/import ownership';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: source row cannot cross client/import ownership';
    END;
END $$;

ROLLBACK;

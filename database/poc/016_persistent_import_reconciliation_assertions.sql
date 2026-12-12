-- Synthetic-only assertions for import payloads and run lineage.
-- Run after 016_persistent_import_reconciliation.sql as disposable database administrator.

DO $$
DECLARE
    import_job_count INTEGER;
    source_record_count INTEGER;
    record_payload JSONB;
BEGIN
    SELECT count(*) INTO import_job_count
    FROM finance_helper_poc.import_jobs
    WHERE id = '30000000-0000-4000-8000-000000000002';
    IF import_job_count <> 1 THEN
        RAISE EXCEPTION 'expected existing synthetic import fixture';
    END IF;

    SELECT count(*) INTO source_record_count
      FROM finance_helper_poc.source_records
     WHERE import_job_id = '30000000-0000-4000-8000-000000000002';
    SELECT record_data INTO record_payload
      FROM finance_helper_poc.source_records
     WHERE import_job_id = '30000000-0000-4000-8000-000000000002'
     LIMIT 1;
    IF source_record_count <> 1 OR jsonb_typeof(record_payload) <> 'object' THEN
        RAISE EXCEPTION 'legacy source-record payload default is not a JSON object';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'reconciliation_run_imports_paired_check'
          AND conrelid = 'finance_helper_poc.reconciliation_runs'::regclass
    ) THEN
        RAISE EXCEPTION 'reconciliation run import lineage constraint is missing';
    END IF;
END;
$$;

INSERT INTO finance_helper_poc.organizations (id, name)
VALUES ('11000000-0000-4000-8000-000000000002', 'Synthetic Foreign Lock Org')
ON CONFLICT (id) DO NOTHING;
INSERT INTO finance_helper_poc.clients (id, organization_id, display_name)
VALUES (
    '13000000-0000-4000-8000-000000000002',
    '11000000-0000-4000-8000-000000000002',
    'Synthetic Foreign Lock Client'
)
ON CONFLICT (id) DO NOTHING;

DO $lock_helper_assertion$
DECLARE function_is_security_definer BOOLEAN;
BEGIN
    SELECT prosecdef INTO function_is_security_definer
    FROM pg_proc
    WHERE oid = 'finance_helper_poc.lock_active_client(uuid)'::regprocedure;
    IF NOT function_is_security_definer THEN
        RAISE EXCEPTION 'lock_active_client must retain its narrow lock capability';
    END IF;
END $lock_helper_assertion$;

-- The ordinary app role can insert only tenant-owned exception cases when it
-- has either the review permission or the reconciliation-run permission.
BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000004', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
BEGIN
    IF NOT finance_helper_poc.has_permission('reconciliation.run') THEN
        RAISE EXCEPTION 'synthetic preparer must have reconciliation.run';
    END IF;
    IF finance_helper_poc.has_permission('exceptions.review') THEN
        RAISE EXCEPTION 'synthetic preparer must not gain exception review';
    END IF;
    IF finance_helper_poc.lock_active_client('13000000-0000-4000-8000-000000000001') <> 'active' THEN
        RAISE EXCEPTION 'preparer must be able to verify and lock an active client without UPDATE permission';
    END IF;
    PERFORM set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000002', true);
    IF finance_helper_poc.lock_active_client('13000000-0000-4000-8000-000000000002') IS NOT NULL THEN
        RAISE EXCEPTION 'lock helper exposed a client outside the caller active membership scope';
    END IF;
    PERFORM set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
    INSERT INTO finance_helper_poc.exception_cases
        (organization_id, client_id, reconciliation_run_id, case_key, status)
    VALUES
        ('11000000-0000-4000-8000-000000000001',
         '13000000-0000-4000-8000-000000000001',
         '14000000-0000-4000-8000-000000000001',
         'generated-by-preparer-016', 'open');
END;
$$;
ROLLBACK;

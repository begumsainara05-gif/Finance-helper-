-- Synthetic proof that the application role cannot promote file metadata
-- beyond quarantine before a real object-storage and scanner integration exists.
-- Run after 018_source_file_quarantine_guard.sql.

BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000006', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);

DO $$
BEGIN
    BEGIN
        UPDATE finance_helper_poc.source_files
        SET scan_state = 'clean'
        WHERE id = '16000000-0000-4000-8000-000000000001';
        RAISE EXCEPTION 'FAIL: application role promoted an unscanned file to clean';
    EXCEPTION WHEN SQLSTATE '55000' THEN
        RAISE NOTICE 'PASS: application role cannot mark a file clean without scanner evidence';
    END;
END $$;

DO $$
BEGIN
    BEGIN
        UPDATE finance_helper_poc.source_files
        SET scan_state = 'pending_scan'
        WHERE id = '16000000-0000-4000-8000-000000000001';
        RAISE EXCEPTION 'FAIL: application role advanced a file without a scanner worker';
    EXCEPTION WHEN SQLSTATE '55000' THEN
        RAISE NOTICE 'PASS: file remains quarantined until scanner worker is implemented';
    END;
END $$;
ROLLBACK;

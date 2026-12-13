-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Fail closed: source_files metadata must remain quarantined until a real,
-- provider-backed scanner worker and immutable scan-evidence path are deployed.
-- A status value is not evidence that a file was scanned.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM finance_helper_poc.source_files
        WHERE scan_state <> 'quarantined'
    ) THEN
        RAISE EXCEPTION
            'Refusing migration: non-quarantined source_files exist without verified scanner evidence';
    END IF;
END $$;

CREATE OR REPLACE FUNCTION finance_helper_poc.enforce_source_file_quarantine_only()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF NEW.scan_state <> 'quarantined' THEN
        RAISE EXCEPTION
            'source files must remain quarantined until provider-backed scanning is implemented'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION finance_helper_poc.enforce_source_file_quarantine_only() FROM PUBLIC;

DROP TRIGGER IF EXISTS source_files_quarantine_only ON finance_helper_poc.source_files;
CREATE TRIGGER source_files_quarantine_only
    BEFORE INSERT OR UPDATE OF scan_state
    ON finance_helper_poc.source_files
    FOR EACH ROW
    EXECUTE FUNCTION finance_helper_poc.enforce_source_file_quarantine_only();

COMMENT ON FUNCTION finance_helper_poc.enforce_source_file_quarantine_only() IS
    'POC fail-closed guard: disallows all scan-state changes until real scanner evidence exists.';

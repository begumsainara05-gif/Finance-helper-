-- Prove the normal application role cannot read or forge scanner evidence.
-- Run after 019_immutable_file_scan_evidence.sql.

DO $$
DECLARE
    evidence_table REGCLASS := 'finance_helper_poc.source_file_scan_attempts'::regclass;
BEGIN
    IF has_table_privilege('finance_helper_app', evidence_table, 'SELECT')
       OR has_table_privilege('finance_helper_app', evidence_table, 'INSERT')
       OR has_table_privilege('finance_helper_app', evidence_table, 'UPDATE')
       OR has_table_privilege('finance_helper_app', evidence_table, 'DELETE') THEN
        RAISE EXCEPTION 'FAIL: application role has access to immutable scan evidence';
    END IF;

    IF NOT (
        SELECT relrowsecurity AND relforcerowsecurity
        FROM pg_class
        WHERE oid = evidence_table
    ) THEN
        RAISE EXCEPTION 'FAIL: scan evidence table must have forced row-level security';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM pg_policies
        WHERE schemaname = 'finance_helper_poc'
          AND tablename = 'source_file_scan_attempts'
    ) THEN
        RAISE EXCEPTION 'FAIL: no application-facing scan evidence RLS policy is allowed in this POC';
    END IF;

    RAISE NOTICE 'PASS: scan evidence is forced-RLS, policy-less, and inaccessible to the application role';
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger
        WHERE tgrelid = 'finance_helper_poc.source_file_scan_attempts'::regclass
          AND tgname = 'source_file_scan_attempts_no_update_delete'
          AND NOT tgisinternal
    ) THEN
        RAISE EXCEPTION 'FAIL: append-only evidence trigger is missing';
    END IF;

    RAISE NOTICE 'PASS: append-only evidence mutation trigger is installed';
END $$;

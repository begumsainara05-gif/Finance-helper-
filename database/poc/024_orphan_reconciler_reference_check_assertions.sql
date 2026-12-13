BEGIN;
-- Capture an optional registered fixture while running as the migration/test owner.
CREATE TEMP TABLE orphan_assertion_fixture ON COMMIT DROP AS
SELECT storage_key, storage_object_version
  FROM finance_helper_poc.source_files
 WHERE storage_object_version IS NOT NULL
 LIMIT 1;
GRANT SELECT ON orphan_assertion_fixture TO finance_helper_orphan_reconciler_worker;

SET LOCAL ROLE finance_helper_orphan_reconciler_worker;
DO $$
DECLARE
    registered_key TEXT;
    registered_version TEXT;
BEGIN
    SELECT storage_key, storage_object_version
      INTO registered_key, registered_version
      FROM orphan_assertion_fixture
     LIMIT 1;
    IF registered_key IS NOT NULL THEN
        IF NOT finance_helper_poc.is_registered_source_file_object(registered_key, registered_version) THEN
            RAISE EXCEPTION 'registered exact object version was not found';
        END IF;
        IF finance_helper_poc.is_registered_source_file_object(registered_key, 'wrong-synthetic-version') THEN
            RAISE EXCEPTION 'unregistered version was incorrectly found';
        END IF;
    END IF;
    IF finance_helper_poc.is_registered_source_file_object(
        'quarantine/00000000-0000-4000-8000-000000000000/unregistered',
        'synthetic-version'
    ) THEN
        RAISE EXCEPTION 'unregistered object was incorrectly found';
    END IF;
END;
$$;
RESET ROLE;

DO $$
BEGIN
    IF has_table_privilege('finance_helper_orphan_reconciler_worker',
                           'finance_helper_poc.source_files', 'SELECT') THEN
        RAISE EXCEPTION 'orphan reconciler must not read source_files directly';
    END IF;
    IF NOT has_function_privilege('finance_helper_orphan_reconciler_worker',
        'finance_helper_poc.is_registered_source_file_object(text,text)', 'EXECUTE') THEN
        RAISE EXCEPTION 'orphan reconciler cannot call restricted object-reference check';
    END IF;
    IF (SELECT rolsuper OR rolbypassrls
          FROM pg_roles WHERE rolname = 'finance_helper_orphan_reconciler_worker') THEN
        RAISE EXCEPTION 'orphan reconciler role must not bypass RLS or be superuser';
    END IF;
END;
$$;
ROLLBACK;

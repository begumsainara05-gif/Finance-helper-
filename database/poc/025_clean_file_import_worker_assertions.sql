BEGIN;
DO $$
DECLARE
    function_name TEXT;
BEGIN
    IF (SELECT rolsuper OR rolbypassrls
          FROM pg_roles WHERE rolname = 'finance_helper_parser_worker') THEN
        RAISE EXCEPTION 'parser worker must not be superuser or bypass RLS';
    END IF;
    IF has_table_privilege('finance_helper_parser_worker',
                           'finance_helper_poc.source_files', 'SELECT')
       OR has_table_privilege('finance_helper_parser_worker',
                           'finance_helper_poc.import_jobs', 'SELECT')
       OR has_table_privilege('finance_helper_parser_worker',
                           'finance_helper_poc.source_records', 'INSERT')
       OR has_table_privilege('finance_helper_parser_worker',
                           'finance_helper_poc.source_file_import_jobs', 'SELECT') THEN
        RAISE EXCEPTION 'parser worker must not have direct table access';
    END IF;
    IF NOT has_function_privilege('finance_helper_parser_worker',
        'finance_helper_poc.enqueue_clean_source_file_import_jobs(integer)', 'EXECUTE')
       OR NOT has_function_privilege('finance_helper_parser_worker',
        'finance_helper_poc.claim_source_file_import_jobs(integer,interval)', 'EXECUTE')
       OR NOT has_function_privilege('finance_helper_parser_worker',
        'finance_helper_poc.complete_source_file_import_job(uuid,uuid,uuid,uuid,text,text,text,jsonb,jsonb)', 'EXECUTE')
       OR NOT has_function_privilege('finance_helper_parser_worker',
        'finance_helper_poc.fail_source_file_import_job(uuid,uuid,uuid,text,interval)', 'EXECUTE') THEN
        RAISE EXCEPTION 'parser worker is missing a narrow queue routine';
    END IF;
    IF has_function_privilege('finance_helper_app',
        'finance_helper_poc.complete_source_file_import_job(uuid,uuid,uuid,uuid,text,text,text,jsonb,jsonb)', 'EXECUTE')
       OR EXISTS (
           SELECT 1
             FROM pg_proc p
             CROSS JOIN LATERAL aclexplode(
                 COALESCE(p.proacl, acldefault('f', p.proowner))
             ) acl
            WHERE p.oid = 'finance_helper_poc.complete_source_file_import_job(uuid,uuid,uuid,uuid,text,text,text,jsonb,jsonb)'::regprocedure
              AND acl.grantee = 0
              AND acl.privilege_type = 'EXECUTE'
       ) THEN
        RAISE EXCEPTION 'parser completion routine must not be callable by app or PUBLIC';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema = 'finance_helper_poc'
           AND table_name = 'source_files'
           AND column_name = 'uploaded_by_user_id'
    ) THEN
        RAISE EXCEPTION 'source file uploader identity is missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes
         WHERE schemaname = 'finance_helper_poc'
           AND indexname = 'import_jobs_source_file_unique_idx'
    ) THEN
        RAISE EXCEPTION 'source file import idempotency index is missing';
    END IF;
END;
$$;
DO $$
DECLARE
    fn RECORD;
BEGIN
    FOR fn IN
        SELECT p.oid::regprocedure AS signature,
               pg_get_userbyid(p.proowner) AS owner,
               p.prosecdef,
               p.proconfig
          FROM pg_proc p
          JOIN pg_namespace n ON n.oid = p.pronamespace
         WHERE n.nspname = 'finance_helper_poc'
           AND p.proname IN (
               'enqueue_clean_source_file_import_jobs',
               'claim_source_file_import_jobs',
               'complete_source_file_import_job',
               'fail_source_file_import_job'
           )
    LOOP
        IF fn.owner <> 'finance_helper_file_lifecycle_owner'
           OR NOT fn.prosecdef
           OR NOT ('search_path=pg_catalog, finance_helper_poc' = ANY(fn.proconfig)) THEN
            RAISE EXCEPTION 'parser queue routine has unsafe owner, security mode or search_path: %', fn.signature;
        END IF;
    END LOOP;
END;
$$;
ROLLBACK;

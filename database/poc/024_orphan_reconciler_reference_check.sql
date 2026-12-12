-- Restricted cross-tenant object-reference check for the orphan reconciler.
-- Synthetic POC only. The worker never receives direct source_files access.
CREATE ROLE finance_helper_orphan_reconciler_worker
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;

GRANT USAGE ON SCHEMA finance_helper_poc
    TO finance_helper_orphan_reconciler_worker,
       finance_helper_file_lifecycle_owner;

CREATE OR REPLACE FUNCTION finance_helper_poc.is_registered_source_file_object(
    p_storage_key TEXT,
    p_object_version TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_storage_key IS NULL OR length(p_storage_key) NOT BETWEEN 16 AND 512
       OR p_storage_key !~ '^quarantine/'
       OR p_object_version IS NULL OR length(p_object_version) NOT BETWEEN 1 AND 512
       OR p_object_version = 'null' THEN
        RAISE EXCEPTION 'object identity is invalid' USING ERRCODE = '22023';
    END IF;

    RETURN EXISTS (
        SELECT 1
          FROM finance_helper_poc.source_files f
         WHERE f.storage_key = p_storage_key
           AND f.storage_object_version = p_object_version
    );
END;
$$;
ALTER FUNCTION finance_helper_poc.is_registered_source_file_object(TEXT, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.is_registered_source_file_object(TEXT, TEXT)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.is_registered_source_file_object(TEXT, TEXT)
    TO finance_helper_orphan_reconciler_worker;

COMMENT ON FUNCTION finance_helper_poc.is_registered_source_file_object(TEXT, TEXT) IS
    'Returns only whether an exact quarantine key/version is registered; used by the isolated orphan reconciler.';

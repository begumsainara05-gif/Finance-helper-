-- Supabase managed-role model assertions. Synthetic disposable database only.
-- Run after 027_supabase_runtime_role.sql.

DO $$
DECLARE
    role_row RECORD;
BEGIN
    SELECT rolcanlogin, rolinherit, rolsuper, rolcreatedb, rolcreaterole,
           rolreplication, rolbypassrls, rolconnlimit
      INTO role_row
      FROM pg_catalog.pg_roles
     WHERE rolname = 'finance_helper_api';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'FAIL: finance_helper_api role is missing';
    END IF;
    IF role_row.rolcanlogin IS NOT TRUE
       OR role_row.rolinherit IS NOT FALSE
       OR role_row.rolsuper IS NOT FALSE
       OR role_row.rolcreatedb IS NOT FALSE
       OR role_row.rolcreaterole IS NOT FALSE
       OR role_row.rolreplication IS NOT FALSE
       OR role_row.rolbypassrls IS NOT FALSE
       OR role_row.rolconnlimit <> 5 THEN
        RAISE EXCEPTION 'FAIL: API login role has unsafe attributes';
    END IF;

    IF NOT pg_catalog.pg_has_role('finance_helper_api', 'finance_helper_app', 'MEMBER')
       OR NOT pg_catalog.pg_has_role('finance_helper_api', 'finance_helper_identity_resolver', 'MEMBER') THEN
        RAISE EXCEPTION 'FAIL: API login role is not a member of both constrained roles';
    END IF;
    IF pg_catalog.pg_has_role('finance_helper_api', 'finance_helper_app', 'USAGE')
       OR pg_catalog.pg_has_role('finance_helper_api', 'finance_helper_identity_resolver', 'USAGE') THEN
        RAISE EXCEPTION 'FAIL: NOINHERIT login unexpectedly inherits group privileges';
    END IF;
    IF pg_catalog.pg_has_role('finance_helper_api', 'finance_helper_file_lifecycle_owner', 'MEMBER')
       OR pg_catalog.pg_has_role('finance_helper_api', 'finance_helper_scanner_worker', 'MEMBER')
       OR pg_catalog.pg_has_role('finance_helper_api', 'finance_helper_parser_worker', 'MEMBER') THEN
        RAISE EXCEPTION 'FAIL: API login has membership in a privileged worker role';
    END IF;
END
$$;

BEGIN;
SET LOCAL ROLE finance_helper_api;

DO $apicheck$
DECLARE
    clients_oid OID;
    identities_oid OID;
BEGIN
    IF current_user <> 'finance_helper_api' THEN
        RAISE EXCEPTION 'FAIL: connection did not begin as the dedicated API login';
    END IF;

    -- Resolve catalog OIDs directly: the login intentionally has no schema USAGE
    -- grant, so parsing schema-qualified relation names as this role must fail.
    SELECT relation.oid INTO clients_oid
      FROM pg_catalog.pg_class AS relation
      JOIN pg_catalog.pg_namespace AS namespace
        ON namespace.oid = relation.relnamespace
     WHERE namespace.nspname = 'finance_helper_poc'
       AND relation.relname = 'clients';
    SELECT relation.oid INTO identities_oid
      FROM pg_catalog.pg_class AS relation
      JOIN pg_catalog.pg_namespace AS namespace
        ON namespace.oid = relation.relnamespace
     WHERE namespace.nspname = 'finance_helper_poc'
       AND relation.relname = 'external_identities';

    IF clients_oid IS NULL OR identities_oid IS NULL THEN
        RAISE EXCEPTION 'FAIL: required catalog objects are missing';
    END IF;
    IF has_table_privilege(current_user, clients_oid, 'SELECT') THEN
        RAISE EXCEPTION 'FAIL: login principal inherited direct tenant-table privileges';
    END IF;
    IF has_table_privilege(current_user, identities_oid, 'SELECT') THEN
        RAISE EXCEPTION 'FAIL: login principal inherited identity-table privileges';
    END IF;
END
$apicheck$;

-- The API login may enter only its two explicitly granted group roles.
DO $workercheck$
BEGIN
    BEGIN
        EXECUTE 'SET LOCAL ROLE finance_helper_file_lifecycle_owner';
        RAISE EXCEPTION 'FAIL: API login unexpectedly assumed the file lifecycle worker role';
    EXCEPTION
        WHEN insufficient_privilege THEN
            NULL;
    END;
END
$workercheck$;

SET LOCAL ROLE finance_helper_identity_resolver;
DO $$
BEGIN
    IF current_user <> 'finance_helper_identity_resolver' THEN
        RAISE EXCEPTION 'FAIL: API login cannot assume resolver role';
    END IF;
    IF NOT has_table_privilege(current_user, 'finance_helper_poc.external_identities', 'SELECT') THEN
        RAISE EXCEPTION 'FAIL: resolver cannot read its exact identity lookup table';
    END IF;
    IF has_table_privilege(current_user, 'finance_helper_poc.clients', 'SELECT')
       OR has_table_privilege(current_user, 'finance_helper_poc.audit_events', 'SELECT') THEN
        RAISE EXCEPTION 'FAIL: resolver has access to tenant business or audit tables';
    END IF;
    IF has_table_privilege(current_user, 'finance_helper_poc.external_identities', 'INSERT')
       OR has_table_privilege(current_user, 'finance_helper_poc.external_identities', 'UPDATE')
       OR has_table_privilege(current_user, 'finance_helper_poc.external_identities', 'DELETE') THEN
        RAISE EXCEPTION 'FAIL: resolver can mutate external identity mappings';
    END IF;
END
$$;

SET LOCAL ROLE finance_helper_app;
DO $$
BEGIN
    IF current_user <> 'finance_helper_app' THEN
        RAISE EXCEPTION 'FAIL: API login cannot assume application role';
    END IF;
    IF NOT has_table_privilege(current_user, 'finance_helper_poc.clients', 'SELECT') THEN
        RAISE EXCEPTION 'FAIL: application role lacks tenant client access';
    END IF;
    IF has_table_privilege(current_user, 'finance_helper_poc.external_identities', 'SELECT') THEN
        RAISE EXCEPTION 'FAIL: application role can read global identity mappings';
    END IF;
    IF has_table_privilege(current_user, 'finance_helper_poc.audit_events', 'UPDATE')
       OR has_table_privilege(current_user, 'finance_helper_poc.audit_events', 'DELETE') THEN
        RAISE EXCEPTION 'FAIL: application role can mutate append-only audit events';
    END IF;
END
$$;
COMMIT;

-- SET LOCAL ROLE must not leak into the next transaction on a pooled session.
DO $$
BEGIN
    IF current_user <> session_user THEN
        RAISE EXCEPTION 'FAIL: transaction-local role leaked after commit';
    END IF;
END
$$;


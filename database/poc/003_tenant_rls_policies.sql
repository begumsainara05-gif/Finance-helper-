-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Run as the disposable database administrator after 001_tenant_schema.sql.
DO $$
BEGIN
    CREATE ROLE finance_helper_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
EXCEPTION WHEN duplicate_object THEN
    ALTER ROLE finance_helper_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
END $$;

REVOKE ALL ON SCHEMA finance_helper_poc FROM PUBLIC;
GRANT USAGE ON SCHEMA finance_helper_poc TO finance_helper_app;

ALTER TABLE finance_helper_poc.memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_helper_poc.memberships FORCE ROW LEVEL SECURITY;
CREATE POLICY membership_self_active ON finance_helper_poc.memberships
    FOR SELECT TO finance_helper_app
    USING (
        user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        AND organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND status = 'active'
    );

ALTER TABLE finance_helper_poc.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_helper_poc.organizations FORCE ROW LEVEL SECURITY;
CREATE POLICY organization_member_read ON finance_helper_poc.organizations
    FOR SELECT TO finance_helper_app
    USING (
        id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND EXISTS (
            SELECT 1 FROM finance_helper_poc.memberships AS m
            WHERE m.organization_id = organizations.id
              AND m.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
              AND m.status = 'active'
        )
    );

-- Baseline tenant RLS. 009 replaces the broad member policy with role-specific
-- SELECT/INSERT/UPDATE policies before the assertion suite runs.
DO $$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY['clients', 'import_jobs', 'source_records', 'reconciliation_runs', 'exception_cases']
    LOOP
        EXECUTE format('ALTER TABLE finance_helper_poc.%I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE finance_helper_poc.%I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format(
            'CREATE POLICY tenant_member_scope ON finance_helper_poc.%I
             FOR ALL TO finance_helper_app
             USING (
                 organization_id = NULLIF(current_setting(''app.current_organization_id'', true), '''')::uuid
                 AND EXISTS (
                     SELECT 1 FROM finance_helper_poc.memberships AS m
                     WHERE m.organization_id = %I.organization_id
                       AND m.user_id = NULLIF(current_setting(''app.current_user_id'', true), '''')::uuid
                       AND m.status = ''active''
                 )
             )
             WITH CHECK (
                 organization_id = NULLIF(current_setting(''app.current_organization_id'', true), '''')::uuid
                 AND EXISTS (
                     SELECT 1 FROM finance_helper_poc.memberships AS m
                     WHERE m.organization_id = %I.organization_id
                       AND m.user_id = NULLIF(current_setting(''app.current_user_id'', true), '''')::uuid
                       AND m.status = ''active''
                 )
             )',
            table_name, table_name, table_name
        );
    END LOOP;
END $$;

GRANT SELECT ON finance_helper_poc.memberships, finance_helper_poc.organizations,
    finance_helper_poc.clients, finance_helper_poc.import_jobs,
    finance_helper_poc.source_records, finance_helper_poc.reconciliation_runs,
    finance_helper_poc.exception_cases TO finance_helper_app;
GRANT INSERT, UPDATE ON finance_helper_poc.clients, finance_helper_poc.import_jobs,
    finance_helper_poc.source_records, finance_helper_poc.reconciliation_runs,
    finance_helper_poc.exception_cases TO finance_helper_app;

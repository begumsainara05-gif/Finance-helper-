-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Run after 003_tenant_rls_policies.sql and before 004_tenant_rls_assertions.sql.
-- Permission checks are evaluated in PostgreSQL under the caller's role.
-- This function is SECURITY INVOKER (the default), not SECURITY DEFINER.

CREATE TABLE finance_helper_poc.role_permissions (
    role TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'reviewer', 'preparer', 'viewer')),
    permission TEXT NOT NULL CHECK (permission IN (
        'org.members.manage',
        'clients.read', 'clients.manage',
        'reconciliation.read', 'reconciliation.run',
        'imports.create', 'imports.manage',
        'exceptions.read', 'exceptions.review'
    )),
    PRIMARY KEY (role, permission)
);

INSERT INTO finance_helper_poc.role_permissions (role, permission)
SELECT role_name, permission_name
FROM (VALUES ('owner'), ('admin')) AS roles(role_name)
CROSS JOIN (VALUES
    ('org.members.manage'),
    ('clients.read'), ('clients.manage'),
    ('reconciliation.read'), ('reconciliation.run'),
    ('imports.create'), ('imports.manage'),
    ('exceptions.read'), ('exceptions.review')
) AS permissions(permission_name);

INSERT INTO finance_helper_poc.role_permissions (role, permission) VALUES
    ('reviewer', 'clients.read'),
    ('reviewer', 'reconciliation.read'),
    ('reviewer', 'exceptions.read'),
    ('reviewer', 'exceptions.review'),
    ('preparer', 'clients.read'),
    ('preparer', 'reconciliation.read'),
    ('preparer', 'imports.create'),
    ('preparer', 'imports.manage'),
    ('preparer', 'reconciliation.run'),
    ('viewer', 'clients.read'),
    ('viewer', 'reconciliation.read'),
    ('viewer', 'exceptions.read');

REVOKE ALL ON finance_helper_poc.role_permissions FROM PUBLIC;
GRANT SELECT ON finance_helper_poc.role_permissions TO finance_helper_app;

CREATE OR REPLACE FUNCTION finance_helper_poc.has_permission(required_permission TEXT)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SET search_path = pg_catalog, finance_helper_poc
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM finance_helper_poc.memberships AS membership
        JOIN finance_helper_poc.role_permissions AS permission
          ON permission.role = membership.role
        WHERE membership.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
          AND membership.organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
          AND membership.status = 'active'
          AND permission.permission = required_permission
    );
$$;

REVOKE ALL ON FUNCTION finance_helper_poc.has_permission(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.has_permission(TEXT) TO finance_helper_app;

-- Replace broad member-only policies with explicit action policies.
DO $$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY['clients', 'import_jobs', 'source_records', 'reconciliation_runs', 'exception_cases']
    LOOP
        EXECUTE format('DROP POLICY tenant_member_scope ON finance_helper_poc.%I', table_name);
    END LOOP;
END $$;

CREATE POLICY clients_read ON finance_helper_poc.clients
    FOR SELECT TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('clients.read')
    );
CREATE POLICY clients_insert ON finance_helper_poc.clients
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('clients.manage')
    );
CREATE POLICY clients_update ON finance_helper_poc.clients
    FOR UPDATE TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('clients.manage')
    )
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('clients.manage')
    );

CREATE POLICY imports_read ON finance_helper_poc.import_jobs
    FOR SELECT TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('reconciliation.read')
    );
CREATE POLICY imports_insert ON finance_helper_poc.import_jobs
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.create')
    );
CREATE POLICY imports_update ON finance_helper_poc.import_jobs
    FOR UPDATE TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.manage')
    )
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.manage')
    );

CREATE POLICY source_records_read ON finance_helper_poc.source_records
    FOR SELECT TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('reconciliation.read')
    );
CREATE POLICY source_records_insert ON finance_helper_poc.source_records
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.create')
    );
CREATE POLICY source_records_update ON finance_helper_poc.source_records
    FOR UPDATE TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.manage')
    )
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.manage')
    );

CREATE POLICY reconciliation_runs_read ON finance_helper_poc.reconciliation_runs
    FOR SELECT TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('reconciliation.read')
    );
CREATE POLICY reconciliation_runs_insert ON finance_helper_poc.reconciliation_runs
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('reconciliation.run')
    );
CREATE POLICY reconciliation_runs_update ON finance_helper_poc.reconciliation_runs
    FOR UPDATE TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('reconciliation.run')
    )
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('reconciliation.run')
    );

CREATE POLICY exception_cases_read ON finance_helper_poc.exception_cases
    FOR SELECT TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('exceptions.read')
    );
CREATE POLICY exception_cases_insert ON finance_helper_poc.exception_cases
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('exceptions.review')
    );
CREATE POLICY exception_cases_update ON finance_helper_poc.exception_cases
    FOR UPDATE TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('exceptions.review')
    )
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('exceptions.review')
    );

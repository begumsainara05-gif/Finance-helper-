-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Run after 001..012. Adds durable-workflow domain constraints, not live app persistence.
-- Raw file bytes are deliberately NOT stored here; object storage is not implemented.

CREATE TABLE finance_helper_poc.source_files (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    storage_key TEXT NOT NULL UNIQUE
        CHECK (length(storage_key) BETWEEN 16 AND 512
               AND storage_key !~ '(^/|(^|/)\.\.?(/|$)|[?#])'),
    content_sha256 TEXT NOT NULL
        CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    byte_size BIGINT NOT NULL CHECK (byte_size BETWEEN 1 AND 4194304),
    detected_content_type TEXT NOT NULL
        CHECK (detected_content_type IN ('text/csv', 'application/octet-stream')),
    scan_state TEXT NOT NULL DEFAULT 'quarantined'
        CHECK (scan_state IN ('quarantined', 'pending_scan', 'clean', 'rejected', 'deleted')),
    retention_expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, client_id, id),
    FOREIGN KEY (organization_id, client_id)
        REFERENCES finance_helper_poc.clients (organization_id, id)
);

ALTER TABLE finance_helper_poc.import_jobs
    ADD COLUMN source_file_id UUID,
    ADD COLUMN valid_record_count INTEGER NOT NULL DEFAULT 0
        CHECK (valid_record_count >= 0),
    ADD COLUMN invalid_record_count INTEGER NOT NULL DEFAULT 0
        CHECK (invalid_record_count >= 0),
    ADD COLUMN started_at TIMESTAMPTZ,
    ADD COLUMN completed_at TIMESTAMPTZ,
    ADD COLUMN failure_code TEXT
        CHECK (failure_code IS NULL OR failure_code ~ '^[a-z0-9_]{1,64}$'),
    ADD CONSTRAINT import_jobs_source_file_fk
        FOREIGN KEY (organization_id, client_id, source_file_id)
        REFERENCES finance_helper_poc.source_files (organization_id, client_id, id),
    ADD CONSTRAINT import_jobs_completion_state_check
        CHECK (
            (status = 'completed' AND completed_at IS NOT NULL)
            OR (status <> 'completed' AND completed_at IS NULL)
        );

ALTER TABLE finance_helper_poc.source_records
    ADD CONSTRAINT source_records_org_client_id_unique
        UNIQUE (organization_id, client_id, id);

CREATE TABLE finance_helper_poc.match_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    reconciliation_run_id UUID NOT NULL,
    result_key TEXT NOT NULL CHECK (length(result_key) BETWEEN 1 AND 160),
    classification TEXT NOT NULL
        CHECK (classification IN ('exact', 'partial', 'duplicate_candidate', 'missing_gstr2b', 'missing_purchase_register')),
    left_source_record_id UUID,
    right_source_record_id UUID,
    difference_summary JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(difference_summary) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, reconciliation_run_id, result_key),
    FOREIGN KEY (organization_id, client_id, reconciliation_run_id)
        REFERENCES finance_helper_poc.reconciliation_runs (organization_id, client_id, id),
    FOREIGN KEY (organization_id, client_id, left_source_record_id)
        REFERENCES finance_helper_poc.source_records (organization_id, client_id, id),
    FOREIGN KEY (organization_id, client_id, right_source_record_id)
        REFERENCES finance_helper_poc.source_records (organization_id, client_id, id),
    CHECK (left_source_record_id IS NOT NULL OR right_source_record_id IS NOT NULL)
);

ALTER TABLE finance_helper_poc.exception_cases
    ADD CONSTRAINT exception_cases_org_client_id_unique
        UNIQUE (organization_id, client_id, id);

CREATE TABLE finance_helper_poc.case_comments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    exception_case_id UUID NOT NULL,
    author_user_id UUID NOT NULL,
    body TEXT NOT NULL CHECK (length(trim(body)) BETWEEN 1 AND 4000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (organization_id, client_id, exception_case_id)
        REFERENCES finance_helper_poc.exception_cases (organization_id, client_id, id),
    FOREIGN KEY (organization_id, author_user_id)
        REFERENCES finance_helper_poc.memberships (organization_id, user_id)
);

CREATE TABLE finance_helper_poc.exception_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    exception_case_id UUID NOT NULL,
    assigned_user_id UUID NOT NULL,
    assigned_by_user_id UUID NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'revoked')),
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_at TIMESTAMPTZ,
    FOREIGN KEY (organization_id, client_id, exception_case_id)
        REFERENCES finance_helper_poc.exception_cases (organization_id, client_id, id),
    FOREIGN KEY (organization_id, assigned_user_id)
        REFERENCES finance_helper_poc.memberships (organization_id, user_id),
    FOREIGN KEY (organization_id, assigned_by_user_id)
        REFERENCES finance_helper_poc.memberships (organization_id, user_id),
    CHECK (
        (status = 'active' AND revoked_at IS NULL)
        OR (status = 'revoked' AND revoked_at IS NOT NULL)
    )
);
CREATE UNIQUE INDEX exception_assignments_one_active_idx
    ON finance_helper_poc.exception_assignments (organization_id, exception_case_id)
    WHERE status = 'active';

CREATE TABLE finance_helper_poc.audit_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES finance_helper_poc.organizations(id),
    actor_user_id UUID NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type ~ '^[a-z][a-z0-9_.]{1,95}$'),
    entity_type TEXT NOT NULL CHECK (entity_type ~ '^[a-z][a-z0-9_]{1,63}$'),
    entity_id TEXT NOT NULL CHECK (length(entity_id) BETWEEN 1 AND 160),
    event_data JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(event_data) = 'object'),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (organization_id, actor_user_id)
        REFERENCES finance_helper_poc.memberships (organization_id, user_id)
);
CREATE INDEX audit_events_org_occurred_idx
    ON finance_helper_poc.audit_events (organization_id, occurred_at DESC);

-- Application-level privileges are backed by a trigger that rejects mutation,
-- including accidental updates/deletes from future roles with broader grants.
CREATE FUNCTION finance_helper_poc.reject_audit_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    RAISE EXCEPTION 'audit events are append-only'
        USING ERRCODE = '55000';
END;
$$;
REVOKE ALL ON FUNCTION finance_helper_poc.reject_audit_mutation() FROM PUBLIC;
CREATE TRIGGER audit_events_no_update
    BEFORE UPDATE OR DELETE ON finance_helper_poc.audit_events
    FOR EACH ROW EXECUTE FUNCTION finance_helper_poc.reject_audit_mutation();

-- Extend the explicit role catalog: audit visibility is owner/admin only.
ALTER TABLE finance_helper_poc.role_permissions
    DROP CONSTRAINT role_permissions_permission_check;
ALTER TABLE finance_helper_poc.role_permissions
    ADD CONSTRAINT role_permissions_permission_check
    CHECK (permission IN (
        'org.members.manage',
        'clients.read', 'clients.manage',
        'reconciliation.read', 'reconciliation.run',
        'imports.create', 'imports.manage',
        'exceptions.read', 'exceptions.review',
        'audit.read'
    ));
INSERT INTO finance_helper_poc.role_permissions (role, permission)
VALUES ('owner', 'audit.read'), ('admin', 'audit.read');

-- Apply RLS to every newly introduced tenant-owned table.
DO $$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'source_files', 'match_results', 'case_comments',
        'exception_assignments', 'audit_events'
    ]
    LOOP
        EXECUTE format('ALTER TABLE finance_helper_poc.%I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE finance_helper_poc.%I FORCE ROW LEVEL SECURITY', table_name);
    END LOOP;
END $$;

CREATE POLICY source_files_read ON finance_helper_poc.source_files
    FOR SELECT TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.manage')
    );
CREATE POLICY source_files_insert ON finance_helper_poc.source_files
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.create')
        AND scan_state IN ('quarantined', 'pending_scan')
    );
CREATE POLICY source_files_update ON finance_helper_poc.source_files
    FOR UPDATE TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.manage')
    )
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.manage')
    );

CREATE POLICY match_results_read ON finance_helper_poc.match_results
    FOR SELECT TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('reconciliation.read')
    );
CREATE POLICY match_results_insert ON finance_helper_poc.match_results
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('reconciliation.run')
    );

CREATE POLICY case_comments_read ON finance_helper_poc.case_comments
    FOR SELECT TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('exceptions.read')
    );
CREATE POLICY case_comments_insert ON finance_helper_poc.case_comments
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND author_user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        AND finance_helper_poc.has_permission('exceptions.review')
    );

CREATE POLICY exception_assignments_read ON finance_helper_poc.exception_assignments
    FOR SELECT TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('exceptions.read')
    );
CREATE POLICY exception_assignments_insert ON finance_helper_poc.exception_assignments
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND assigned_by_user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        AND finance_helper_poc.has_permission('exceptions.review')
    );
CREATE POLICY exception_assignments_update ON finance_helper_poc.exception_assignments
    FOR UPDATE TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('exceptions.review')
    )
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('exceptions.review')
    );

CREATE POLICY audit_events_read ON finance_helper_poc.audit_events
    FOR SELECT TO finance_helper_app
    USING (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('audit.read')
    );
CREATE POLICY audit_events_insert ON finance_helper_poc.audit_events
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND actor_user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
    );

GRANT SELECT ON finance_helper_poc.source_files, finance_helper_poc.match_results,
    finance_helper_poc.case_comments, finance_helper_poc.exception_assignments,
    finance_helper_poc.audit_events TO finance_helper_app;
GRANT INSERT ON finance_helper_poc.source_files, finance_helper_poc.match_results,
    finance_helper_poc.case_comments, finance_helper_poc.exception_assignments,
    finance_helper_poc.audit_events TO finance_helper_app;
REVOKE UPDATE ON finance_helper_poc.source_files, finance_helper_poc.exception_assignments
    FROM finance_helper_app;
GRANT UPDATE (scan_state, retention_expires_at)
    ON finance_helper_poc.source_files TO finance_helper_app;
GRANT UPDATE (status, revoked_at)
    ON finance_helper_poc.exception_assignments TO finance_helper_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA finance_helper_poc TO finance_helper_app;

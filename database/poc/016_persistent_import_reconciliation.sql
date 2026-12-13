-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Adds parsed-row persistence and run-to-import lineage. Original file bytes are
-- discarded after bounded parsing; this does NOT implement private object storage.

ALTER TABLE finance_helper_poc.import_jobs
    ADD COLUMN source_type TEXT NOT NULL DEFAULT 'purchase_register'
        CHECK (source_type IN ('gstr2b', 'purchase_register')),
    ADD COLUMN source_sha256 TEXT
        CHECK (source_sha256 IS NULL OR source_sha256 ~ '^[0-9a-f]{64}$'),
    ADD COLUMN request_sha256 TEXT
        CHECK (request_sha256 IS NULL OR request_sha256 ~ '^[0-9a-f]{64}$'),
    ADD COLUMN source_byte_size BIGINT
        CHECK (source_byte_size IS NULL OR source_byte_size BETWEEN 1 AND 4194304),
    ADD COLUMN validation_summary JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(validation_summary) = 'object');

ALTER TABLE finance_helper_poc.source_records
    ADD COLUMN record_data JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(record_data) = 'object');

ALTER TABLE finance_helper_poc.reconciliation_runs
    ADD COLUMN gstr2b_import_job_id UUID,
    ADD COLUMN purchase_register_import_job_id UUID,
    ADD COLUMN request_sha256 TEXT
        CHECK (request_sha256 IS NULL OR request_sha256 ~ '^[0-9a-f]{64}$'),
    ADD COLUMN result_count INTEGER NOT NULL DEFAULT 0 CHECK (result_count >= 0),
    ADD COLUMN started_at TIMESTAMPTZ,
    ADD COLUMN completed_at TIMESTAMPTZ,
    ADD CONSTRAINT reconciliation_run_imports_paired_check
        CHECK (
            (gstr2b_import_job_id IS NULL AND purchase_register_import_job_id IS NULL)
            OR
            (gstr2b_import_job_id IS NOT NULL AND purchase_register_import_job_id IS NOT NULL)
        ),
    ADD CONSTRAINT reconciliation_run_gstr2b_import_fk
        FOREIGN KEY (organization_id, client_id, gstr2b_import_job_id)
        REFERENCES finance_helper_poc.import_jobs (organization_id, client_id, id),
    ADD CONSTRAINT reconciliation_run_purchase_import_fk
        FOREIGN KEY (organization_id, client_id, purchase_register_import_job_id)
        REFERENCES finance_helper_poc.import_jobs (organization_id, client_id, id);

CREATE INDEX import_jobs_org_created_idx
    ON finance_helper_poc.import_jobs (organization_id, created_at DESC, id DESC);
CREATE INDEX source_records_import_row_idx
    ON finance_helper_poc.source_records (organization_id, import_job_id, source_row_number);
CREATE INDEX match_results_run_created_idx
    ON finance_helper_poc.match_results (organization_id, reconciliation_run_id, created_at, id);

-- Exception cases created by the deterministic reconciliation process are
-- system-generated workflow records, so reconciliation.run may insert them.
DROP POLICY exception_cases_insert ON finance_helper_poc.exception_cases;
CREATE POLICY exception_cases_insert ON finance_helper_poc.exception_cases
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND (
            finance_helper_poc.has_permission('exceptions.review')
            OR finance_helper_poc.has_permission('reconciliation.run')
        )
    );

-- Narrow lock helper: preparers may import but must not receive client UPDATE
-- rights merely to lock an active client row. The function checks transaction-
-- local organization context before taking a key-share lock.
CREATE OR REPLACE FUNCTION finance_helper_poc.lock_active_client(target_client_id UUID)
RETURNS TEXT
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $lock_active_client$
DECLARE
    current_org UUID;
    client_status TEXT;
BEGIN
    current_org := NULLIF(current_setting('app.current_organization_id', true), '')::uuid;
    IF current_org IS NULL OR target_client_id IS NULL THEN
        RETURN NULL;
    END IF;
    -- This privileged lock helper is callable only inside an imports.create
    -- authorization context established from a verified identity.
    IF NOT finance_helper_poc.has_permission('imports.create') THEN
        RETURN NULL;
    END IF;

    SELECT status
      INTO client_status
      FROM finance_helper_poc.clients
     WHERE organization_id = current_org
       AND id = target_client_id
     FOR KEY SHARE;

    RETURN client_status;
END;
$lock_active_client$;
REVOKE ALL ON FUNCTION finance_helper_poc.lock_active_client(UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.lock_active_client(UUID) TO finance_helper_app;

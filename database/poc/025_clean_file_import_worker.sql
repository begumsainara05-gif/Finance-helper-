-- Leased post-scan CSV normalization pipeline.
-- Synthetic-data POC only. Only verified clean immutable file versions are parsed.
ALTER TABLE finance_helper_poc.source_files
    ADD COLUMN uploaded_by_user_id UUID,
    ADD CONSTRAINT source_files_uploader_membership_fk
        FOREIGN KEY (organization_id, uploaded_by_user_id)
        REFERENCES finance_helper_poc.memberships (organization_id, user_id);

-- Bind the recorded uploader to the verified transaction identity; the API
-- cannot attribute a file to another tenant member.
DROP POLICY source_files_insert ON finance_helper_poc.source_files;
CREATE POLICY source_files_insert ON finance_helper_poc.source_files
    FOR INSERT TO finance_helper_app
    WITH CHECK (
        organization_id = NULLIF(current_setting('app.current_organization_id', true), '')::uuid
        AND finance_helper_poc.has_permission('imports.create')
        AND scan_state = 'quarantined'
        AND uploaded_by_user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
    );

CREATE UNIQUE INDEX import_jobs_source_file_unique_idx
    ON finance_helper_poc.import_jobs (organization_id, source_file_id)
    WHERE source_file_id IS NOT NULL;

CREATE ROLE finance_helper_parser_worker
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA finance_helper_poc TO finance_helper_parser_worker,
    finance_helper_file_lifecycle_owner;

CREATE TABLE finance_helper_poc.source_file_import_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    source_file_id UUID NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'failed', 'completed', 'dead_letter')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count BETWEEN 0 AND 5),
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ,
    failure_code TEXT CHECK (failure_code IS NULL OR failure_code ~ '^[a-z0-9_]{1,64}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    UNIQUE (organization_id, source_file_id),
    FOREIGN KEY (organization_id, client_id, source_file_id)
        REFERENCES finance_helper_poc.source_files (organization_id, client_id, id),
    CHECK (
        (status = 'processing' AND lease_token IS NOT NULL AND lease_expires_at IS NOT NULL)
        OR (status <> 'processing' AND lease_token IS NULL AND lease_expires_at IS NULL)
    ),
    CHECK (
        (status = 'completed' AND completed_at IS NOT NULL)
        OR (status <> 'completed' AND completed_at IS NULL)
    )
);
CREATE INDEX source_file_import_claim_idx
    ON finance_helper_poc.source_file_import_jobs (status, next_attempt_at, created_at);

ALTER TABLE finance_helper_poc.source_file_import_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_helper_poc.source_file_import_jobs FORCE ROW LEVEL SECURITY;
CREATE POLICY source_file_import_jobs_lifecycle_owner_all
    ON finance_helper_poc.source_file_import_jobs
    FOR ALL TO finance_helper_file_lifecycle_owner
    USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE
    ON finance_helper_poc.source_file_import_jobs TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON finance_helper_poc.source_file_import_jobs
    FROM PUBLIC, finance_helper_app, finance_helper_parser_worker,
         finance_helper_scanner_worker, finance_helper_intake_worker,
         finance_helper_retention_worker, finance_helper_compliance_officer;

-- The lifecycle owner performs the atomic post-scan normalization commit.
CREATE POLICY import_jobs_lifecycle_owner_all
    ON finance_helper_poc.import_jobs
    FOR ALL TO finance_helper_file_lifecycle_owner
    USING (true) WITH CHECK (true);
CREATE POLICY source_records_lifecycle_owner_all
    ON finance_helper_poc.source_records
    FOR ALL TO finance_helper_file_lifecycle_owner
    USING (true) WITH CHECK (true);
CREATE POLICY audit_events_lifecycle_owner_insert
    ON finance_helper_poc.audit_events
    FOR INSERT TO finance_helper_file_lifecycle_owner
    WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE ON finance_helper_poc.import_jobs
    TO finance_helper_file_lifecycle_owner;
GRANT SELECT, INSERT ON finance_helper_poc.source_records,
    finance_helper_poc.audit_events TO finance_helper_file_lifecycle_owner;

CREATE FUNCTION finance_helper_poc.enqueue_clean_source_file_import_jobs(
    p_limit INTEGER DEFAULT 500
)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE inserted_count INTEGER;
BEGIN
    IF p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'import enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    WITH eligible AS (
        SELECT f.organization_id, f.client_id, f.id
          FROM finance_helper_poc.source_files f
         WHERE f.scan_state = 'clean'
           AND f.storage_object_version IS NOT NULL
           AND f.source_type IS NOT NULL
           AND f.idempotency_key IS NOT NULL
           AND f.request_sha256 IS NOT NULL
           AND f.uploaded_by_user_id IS NOT NULL
           AND (f.retention_expires_at IS NULL OR f.retention_expires_at > clock_timestamp())
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.import_jobs i
                WHERE i.organization_id = f.organization_id
                  AND i.source_file_id = f.id
           )
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs d
                WHERE d.organization_id = f.organization_id
                  AND d.source_file_id = f.id
                  AND d.status IN ('queued', 'processing', 'blocked_legal_hold', 'failed')
           )
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_import_jobs j
                WHERE j.organization_id = f.organization_id
                  AND j.source_file_id = f.id
           )
         ORDER BY f.created_at, f.id
         LIMIT p_limit
         FOR UPDATE OF f SKIP LOCKED
    )
    INSERT INTO finance_helper_poc.source_file_import_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT organization_id, client_id, id, 'queued'
      FROM eligible
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_clean_source_file_import_jobs(INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_clean_source_file_import_jobs(INTEGER)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_clean_source_file_import_jobs(INTEGER)
    TO finance_helper_parser_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_import_jobs(
    p_limit INTEGER DEFAULT 10,
    p_lease_duration INTERVAL DEFAULT interval '10 minutes'
)
RETURNS TABLE (
    job_id UUID,
    organization_id UUID,
    client_id UUID,
    source_file_id UUID,
    storage_key TEXT,
    object_version TEXT,
    object_sha256 TEXT,
    byte_size BIGINT,
    source_type TEXT,
    idempotency_key TEXT,
    request_sha256 TEXT,
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 50
       OR p_lease_duration IS NULL OR p_lease_duration <= interval '0'
       OR p_lease_duration > interval '30 minutes' THEN
        RAISE EXCEPTION 'import claim bounds are invalid' USING ERRCODE = '22023';
    END IF;

    UPDATE finance_helper_poc.source_file_import_jobs AS expired_job
       SET status = 'dead_letter', lease_token = NULL, lease_expires_at = NULL,
           failure_code = 'attempt_limit_exhausted'
     WHERE expired_job.status = 'processing'
       AND expired_job.lease_expires_at <= clock_timestamp()
       AND expired_job.attempt_count >= 5;

    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_import_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND j.attempt_count < 5
           AND f.scan_state = 'clean'
           AND (f.retention_expires_at IS NULL OR f.retention_expires_at > clock_timestamp())
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs d
                WHERE d.organization_id = j.organization_id
                  AND d.source_file_id = j.source_file_id
                  AND d.status IN ('queued', 'processing', 'blocked_legal_hold', 'failed')
           )
         ORDER BY f.created_at, j.created_at, j.id
         LIMIT p_limit
         FOR UPDATE OF j SKIP LOCKED
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_import_jobs j
           SET status = 'processing',
               attempt_count = j.attempt_count + 1,
               lease_token = gen_random_uuid(),
               lease_expires_at = clock_timestamp() + p_lease_duration,
               failure_code = NULL
          FROM candidates c
         WHERE j.id = c.id
        RETURNING j.*
    )
    SELECT c.id, c.organization_id, c.client_id, c.source_file_id,
           f.storage_key, f.storage_object_version, f.content_sha256,
           f.byte_size, f.source_type, f.idempotency_key, f.request_sha256,
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_import_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_import_jobs(INTEGER, INTERVAL)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_import_jobs(INTEGER, INTERVAL)
    TO finance_helper_parser_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_import_job(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_source_file_id UUID,
    p_object_version TEXT,
    p_object_sha256 TEXT,
    p_parser_version TEXT,
    p_valid_rows JSONB,
    p_errors JSONB
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_import_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
    import_id UUID;
    row_item JSONB;
    row_number INTEGER;
    valid_count INTEGER;
    error_count INTEGER;
    summary_errors JSONB;
    final_status TEXT;
    failure_code TEXT;
BEGIN
    IF p_organization_id IS NULL OR p_job_id IS NULL OR p_lease_token IS NULL
       OR p_source_file_id IS NULL OR p_object_version IS NULL
       OR p_object_sha256 IS NULL OR p_object_sha256 !~ '^[0-9a-f]{64}$'
       OR p_parser_version IS NULL OR length(trim(p_parser_version)) NOT BETWEEN 1 AND 80
       OR p_valid_rows IS NULL OR jsonb_typeof(p_valid_rows) <> 'array'
       OR p_errors IS NULL OR jsonb_typeof(p_errors) <> 'array' THEN
        RAISE EXCEPTION 'import result metadata is invalid' USING ERRCODE = '22023';
    END IF;
    valid_count := jsonb_array_length(p_valid_rows);
    error_count := jsonb_array_length(p_errors);
    IF valid_count > 5000 OR error_count > 5000 THEN
        RAISE EXCEPTION 'import result row bounds exceeded' USING ERRCODE = '22023';
    END IF;

    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_import_jobs
     WHERE organization_id = p_organization_id
       AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp()
       OR job_row.source_file_id <> p_source_file_id THEN
        RAISE EXCEPTION 'import job lease is stale or invalid' USING ERRCODE = '23514';
    END IF;

    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state <> 'clean'
       OR file_row.storage_object_version IS DISTINCT FROM p_object_version
       OR file_row.content_sha256 IS DISTINCT FROM p_object_sha256
       OR file_row.uploaded_by_user_id IS NULL
       OR file_row.source_type IS NULL
       OR file_row.idempotency_key IS NULL
       OR file_row.request_sha256 IS NULL THEN
        RAISE EXCEPTION 'clean source file identity is unavailable' USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.import_jobs i
         WHERE i.organization_id = p_organization_id
           AND i.source_file_id = p_source_file_id
    ) THEN
        RAISE EXCEPTION 'source file has already been imported' USING ERRCODE = '23505';
    END IF;

    FOR row_item IN SELECT value FROM jsonb_array_elements(p_valid_rows)
    LOOP
        IF jsonb_typeof(row_item) <> 'object'
           OR (SELECT count(*) FROM jsonb_object_keys(row_item)) <> 11
           OR NOT (row_item ?& ARRAY[
               'supplier_gstin', 'recipient_gstin', 'document_type',
               'invoice_number', 'invoice_date', 'taxable_value',
               'igst', 'cgst', 'sgst', 'cess', 'source_row'
           ])
           OR COALESCE(row_item->>'source_row', '') !~ '^[1-9][0-9]{0,8}$' THEN
            RAISE EXCEPTION 'normalized row structure is invalid' USING ERRCODE = '22023';
        END IF;
        row_number := (row_item->>'source_row')::INTEGER;
    END LOOP;

    -- Treat parser output as untrusted at this privileged persistence boundary.
    -- Every diagnostic must have the exact shape and a bounded message length.
    FOR row_item IN SELECT value FROM jsonb_array_elements(p_errors)
    LOOP
        IF jsonb_typeof(row_item) <> 'object'
           OR (SELECT count(*) FROM jsonb_object_keys(row_item)) <> 2
           OR NOT (row_item ?& ARRAY['row', 'message'])
           OR COALESCE(row_item->>'row', '') !~ '^[1-9][0-9]{0,8}
      FROM (
          SELECT value, ordinality
            FROM jsonb_array_elements(p_errors) WITH ORDINALITY
           ORDER BY ordinality
           LIMIT 50
      ) e;

    final_status := CASE WHEN valid_count > 0 THEN 'completed' ELSE 'failed' END;
    failure_code := CASE WHEN valid_count > 0 THEN NULL ELSE 'no_valid_records' END;

    INSERT INTO finance_helper_poc.import_jobs (
        organization_id, client_id, idempotency_key, status, source_type,
        source_sha256, request_sha256, source_byte_size, validation_summary,
        source_file_id, valid_record_count, invalid_record_count,
        started_at, completed_at, failure_code
    ) VALUES (
        p_organization_id, file_row.client_id, file_row.idempotency_key,
        final_status, file_row.source_type, file_row.content_sha256,
        file_row.request_sha256, file_row.byte_size,
        jsonb_build_object(
            'parser_version', p_parser_version,
            'errors', summary_errors,
            'errors_truncated', error_count > 50
        ),
        file_row.id, valid_count, error_count, clock_timestamp(),
        CASE WHEN final_status = 'completed' THEN clock_timestamp() ELSE NULL END,
        failure_code
    ) RETURNING id INTO import_id;

    FOR row_item IN SELECT value FROM jsonb_array_elements(p_valid_rows)
    LOOP
        row_number := (row_item->>'source_row')::INTEGER;
        INSERT INTO finance_helper_poc.source_records (
            organization_id, client_id, import_job_id, source_row_number, record_data
        ) VALUES (
            p_organization_id, file_row.client_id, import_id, row_number, row_item
        );
    END LOOP;

    INSERT INTO finance_helper_poc.audit_events (
        organization_id, actor_user_id, event_type, entity_type, entity_id, event_data
    ) VALUES (
        p_organization_id, file_row.uploaded_by_user_id,
        'source_file.import_processed', 'import_job', import_id::text,
        jsonb_build_object(
            'source_file_id', file_row.id,
            'source_type', file_row.source_type,
            'valid_record_count', valid_count,
            'invalid_record_count', error_count,
            'parser_version', p_parser_version,
            'source_sha256', file_row.content_sha256
        )
    );

    UPDATE finance_helper_poc.source_file_import_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE organization_id = p_organization_id AND id = p_job_id;
    RETURN import_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_import_job(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, JSONB
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_import_job(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, JSONB
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_import_job(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, JSONB
) TO finance_helper_parser_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_import_job(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_failure_code TEXT,
    p_retry_after INTERVAL DEFAULT interval '5 minutes'
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_organization_id IS NULL OR p_job_id IS NULL OR p_lease_token IS NULL
       OR p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after IS NULL OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'import retry metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_import_jobs
       SET status = CASE WHEN attempt_count >= 5 THEN 'dead_letter' ELSE 'failed' END,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after,
           lease_token = NULL,
           lease_expires_at = NULL,
           completed_at = NULL
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_import_job(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_import_job(UUID, UUID, UUID, TEXT, INTERVAL)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_import_job(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_parser_worker;

COMMENT ON TABLE finance_helper_poc.source_file_import_jobs IS
    'Leased post-scan parser queue. Only the parser worker role may enqueue, claim and submit results through narrow routines.';

           OR jsonb_typeof(row_item->'message') <> 'string'
           OR char_length(row_item->>'message') > 300 THEN
            RAISE EXCEPTION 'parser validation error structure is invalid' USING ERRCODE = '22023';
        END IF;
    END LOOP;

    SELECT COALESCE(jsonb_agg(value ORDER BY ordinality), '[]'::jsonb)
      INTO summary_errors
      FROM (
          SELECT value, ordinality
            FROM jsonb_array_elements(p_errors) WITH ORDINALITY
           ORDER BY ordinality
           LIMIT 50
      ) e;

    final_status := CASE WHEN valid_count > 0 THEN 'completed' ELSE 'failed' END;
    failure_code := CASE WHEN valid_count > 0 THEN NULL ELSE 'no_valid_records' END;

    INSERT INTO finance_helper_poc.import_jobs (
        organization_id, client_id, idempotency_key, status, source_type,
        source_sha256, request_sha256, source_byte_size, validation_summary,
        source_file_id, valid_record_count, invalid_record_count,
        started_at, completed_at, failure_code
    ) VALUES (
        p_organization_id, file_row.client_id, file_row.idempotency_key,
        final_status, file_row.source_type, file_row.content_sha256,
        file_row.request_sha256, file_row.byte_size,
        jsonb_build_object(
            'parser_version', p_parser_version,
            'errors', summary_errors,
            'errors_truncated', error_count > 50
        ),
        file_row.id, valid_count, error_count, clock_timestamp(),
        CASE WHEN final_status = 'completed' THEN clock_timestamp() ELSE NULL END,
        failure_code
    ) RETURNING id INTO import_id;

    FOR row_item IN SELECT value FROM jsonb_array_elements(p_valid_rows)
    LOOP
        row_number := (row_item->>'source_row')::INTEGER;
        INSERT INTO finance_helper_poc.source_records (
            organization_id, client_id, import_job_id, source_row_number, record_data
        ) VALUES (
            p_organization_id, file_row.client_id, import_id, row_number, row_item
        );
    END LOOP;

    INSERT INTO finance_helper_poc.audit_events (
        organization_id, actor_user_id, event_type, entity_type, entity_id, event_data
    ) VALUES (
        p_organization_id, file_row.uploaded_by_user_id,
        'source_file.import_processed', 'import_job', import_id::text,
        jsonb_build_object(
            'source_file_id', file_row.id,
            'source_type', file_row.source_type,
            'valid_record_count', valid_count,
            'invalid_record_count', error_count,
            'parser_version', p_parser_version,
            'source_sha256', file_row.content_sha256
        )
    );

    UPDATE finance_helper_poc.source_file_import_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE organization_id = p_organization_id AND id = p_job_id;
    RETURN import_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_import_job(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, JSONB
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_import_job(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, JSONB
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_import_job(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, JSONB, JSONB
) TO finance_helper_parser_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_import_job(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_failure_code TEXT,
    p_retry_after INTERVAL DEFAULT interval '5 minutes'
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_organization_id IS NULL OR p_job_id IS NULL OR p_lease_token IS NULL
       OR p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after IS NULL OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'import retry metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_import_jobs
       SET status = CASE WHEN attempt_count >= 5 THEN 'dead_letter' ELSE 'failed' END,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after,
           lease_token = NULL,
           lease_expires_at = NULL,
           completed_at = NULL
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_import_job(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_import_job(UUID, UUID, UUID, TEXT, INTERVAL)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_import_job(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_parser_worker;

COMMENT ON TABLE finance_helper_poc.source_file_import_jobs IS
    'Leased post-scan parser queue. Only the parser worker role may enqueue, claim and submit results through narrow routines.';

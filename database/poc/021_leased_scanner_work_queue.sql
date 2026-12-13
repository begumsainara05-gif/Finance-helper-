-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Adds a leased scanner outbox. Scanner workers receive exact immutable object
-- metadata through a narrow claim function and submit results with lease fencing.

CREATE ROLE finance_helper_intake_worker
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA finance_helper_poc
    TO finance_helper_intake_worker;

CREATE TABLE finance_helper_poc.source_file_scan_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    source_file_id UUID NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'failed', 'completed')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ,
    failure_code TEXT
        CHECK (failure_code IS NULL OR failure_code ~ '^[a-z0-9_]{1,64}$'),
    requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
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
CREATE INDEX source_file_scan_claim_idx
    ON finance_helper_poc.source_file_scan_jobs (status, next_attempt_at, requested_at);

ALTER TABLE finance_helper_poc.source_file_scan_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_helper_poc.source_file_scan_jobs FORCE ROW LEVEL SECURITY;
CREATE POLICY file_scan_jobs_lifecycle_owner_all
    ON finance_helper_poc.source_file_scan_jobs
    FOR ALL TO finance_helper_file_lifecycle_owner
    USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE
    ON finance_helper_poc.source_file_scan_jobs TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON finance_helper_poc.source_file_scan_jobs
    FROM PUBLIC, finance_helper_app, finance_helper_scanner_worker,
         finance_helper_retention_worker, finance_helper_compliance_officer,
         finance_helper_intake_worker;

CREATE FUNCTION finance_helper_poc.enqueue_source_file_scan_jobs(
    p_limit INTEGER DEFAULT 500
)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    inserted_count INTEGER;
BEGIN
    IF p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'scan enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    WITH eligible AS (
        SELECT f.organization_id, f.client_id, f.id
          FROM finance_helper_poc.source_files f
         WHERE f.scan_state = 'quarantined'
           AND f.storage_object_version IS NOT NULL
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs d
                WHERE d.organization_id = f.organization_id
                  AND d.source_file_id = f.id
                  AND d.status IN ('queued', 'processing', 'blocked_legal_hold', 'failed')
           )
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_scan_jobs j
                WHERE j.organization_id = f.organization_id
                  AND j.source_file_id = f.id
           )
         ORDER BY f.created_at, f.id
         LIMIT p_limit
         FOR UPDATE OF f SKIP LOCKED
    ), inserted AS (
        INSERT INTO finance_helper_poc.source_file_scan_jobs
            (organization_id, client_id, source_file_id, status)
        SELECT organization_id, client_id, id, 'queued'
          FROM eligible
        ON CONFLICT (organization_id, source_file_id) DO NOTHING
        RETURNING organization_id, source_file_id
    )
    UPDATE finance_helper_poc.source_files f
       SET scan_state = 'pending_scan'
      FROM inserted i
     WHERE f.organization_id = i.organization_id
       AND f.id = i.source_file_id;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_source_file_scan_jobs(INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_source_file_scan_jobs(INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_source_file_scan_jobs(INTEGER)
    TO finance_helper_intake_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_scan_jobs(
    p_limit INTEGER DEFAULT 20,
    p_lease_duration INTERVAL DEFAULT interval '5 minutes'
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
    detected_content_type TEXT,
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 100
       OR p_lease_duration IS NULL OR p_lease_duration <= interval '0'
       OR p_lease_duration > interval '30 minutes' THEN
        RAISE EXCEPTION 'scan claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_scan_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state = 'pending_scan'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs d
                WHERE d.organization_id = j.organization_id
                  AND d.source_file_id = j.source_file_id
                  AND d.status IN ('queued', 'processing', 'blocked_legal_hold', 'failed')
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         LIMIT p_limit
         FOR UPDATE OF j SKIP LOCKED
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_scan_jobs j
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
           f.byte_size, f.detected_content_type, c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_scan_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_scan_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_scan_jobs(INTEGER, INTERVAL)
    TO finance_helper_scanner_worker;

-- Remove the pre-lease routine so no worker can bypass queue claims.
DROP FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
);

CREATE FUNCTION finance_helper_poc.record_source_file_scan_result(
    p_organization_id UUID,
    p_scan_job_id UUID,
    p_lease_token UUID,
    p_source_file_id UUID,
    p_object_version TEXT,
    p_object_sha256 TEXT,
    p_scanned_object_version TEXT,
    p_scanned_sha256 TEXT,
    p_scanner_product TEXT,
    p_scanner_version TEXT,
    p_signature_database_version TEXT,
    p_signature_database_updated_at TIMESTAMPTZ,
    p_verdict TEXT,
    p_failure_code TEXT,
    p_started_at TIMESTAMPTZ,
    p_completed_at TIMESTAMPTZ,
    p_correlation_id UUID,
    p_max_signature_age INTERVAL,
    p_max_scan_duration INTERVAL
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_row finance_helper_poc.source_file_scan_jobs%ROWTYPE;
    next_attempt INTEGER;
    attempt_id UUID;
    target_state TEXT;
    current_time_utc TIMESTAMPTZ := clock_timestamp();
BEGIN
    IF p_organization_id IS NULL OR p_scan_job_id IS NULL
       OR p_lease_token IS NULL OR p_source_file_id IS NULL
       OR p_correlation_id IS NULL THEN
        RAISE EXCEPTION 'scan identity and lease fields are required' USING ERRCODE = '22023';
    END IF;
    IF p_verdict NOT IN ('clean', 'rejected', 'error')
       OR (p_verdict = 'clean' AND p_failure_code IS NOT NULL)
       OR (p_verdict IN ('rejected', 'error')
           AND (p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$')) THEN
        RAISE EXCEPTION 'scan verdict or failure code is invalid' USING ERRCODE = '22023';
    END IF;
    IF p_object_version IS NULL OR length(p_object_version) NOT BETWEEN 1 AND 512
       OR p_scanned_object_version IS DISTINCT FROM p_object_version
       OR p_object_sha256 IS NULL OR p_scanned_sha256 IS NULL
       OR p_object_sha256 !~ '^[0-9a-f]{64}$'
       OR p_scanned_sha256 IS DISTINCT FROM p_object_sha256 THEN
        RAISE EXCEPTION 'scan result must bind to the exact immutable object digest and version'
            USING ERRCODE = '23514';
    END IF;
    IF p_scanner_product IS NULL OR length(trim(p_scanner_product)) NOT BETWEEN 1 AND 120
       OR p_scanner_version IS NULL OR length(trim(p_scanner_version)) NOT BETWEEN 1 AND 80
       OR p_signature_database_version IS NULL
       OR length(trim(p_signature_database_version)) NOT BETWEEN 1 AND 120 THEN
        RAISE EXCEPTION 'scanner identity and signature metadata are required'
            USING ERRCODE = '22023';
    END IF;
    IF p_signature_database_updated_at IS NULL
       OR p_signature_database_updated_at > current_time_utc + interval '2 minutes'
       OR p_max_signature_age IS NULL OR p_max_signature_age <= interval '0'
       OR p_signature_database_updated_at < current_time_utc - p_max_signature_age THEN
        RAISE EXCEPTION 'scanner signatures are outside the approved freshness window'
            USING ERRCODE = '23514';
    END IF;
    IF p_started_at IS NULL OR p_completed_at IS NULL
       OR p_started_at > current_time_utc + interval '2 minutes'
       OR p_completed_at > current_time_utc + interval '2 minutes'
       OR p_completed_at < p_started_at
       OR p_max_scan_duration IS NULL OR p_max_scan_duration <= interval '0'
       OR p_completed_at - p_started_at > p_max_scan_duration THEN
        RAISE EXCEPTION 'scan timestamps or duration are outside policy'
            USING ERRCODE = '23514';
    END IF;

    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_scan_jobs
     WHERE organization_id = p_organization_id
       AND id = p_scan_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.source_file_id <> p_source_file_id
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= current_time_utc THEN
        RAISE EXCEPTION 'scan job lease is missing, stale or mismatched'
            USING ERRCODE = '55000';
    END IF;

    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state <> 'pending_scan'
       OR file_row.storage_object_version IS NULL
       OR file_row.storage_object_version <> p_object_version
       OR file_row.content_sha256 <> p_object_sha256 THEN
        RAISE EXCEPTION 'scan evidence does not match an eligible quarantined object'
            USING ERRCODE = '23514';
    END IF;

    SELECT COALESCE(max(attempt_number), 0) + 1 INTO next_attempt
      FROM finance_helper_poc.source_file_scan_attempts
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id;

    INSERT INTO finance_helper_poc.source_file_scan_attempts (
        organization_id, client_id, source_file_id, attempt_number,
        object_version, object_sha256, scanned_object_version, scanned_sha256,
        scanner_product, scanner_version, signature_database_version,
        signature_database_updated_at, verdict, failure_code,
        started_at, completed_at, correlation_id
    ) VALUES (
        p_organization_id, file_row.client_id, p_source_file_id, next_attempt,
        p_object_version, p_object_sha256, p_scanned_object_version, p_scanned_sha256,
        p_scanner_product, p_scanner_version, p_signature_database_version,
        p_signature_database_updated_at, p_verdict, p_failure_code,
        p_started_at, p_completed_at, p_correlation_id
    ) RETURNING id INTO attempt_id;

    target_state := CASE p_verdict
        WHEN 'clean' THEN 'clean'
        WHEN 'rejected' THEN 'rejected'
        ELSE 'pending_scan'
    END;
    UPDATE finance_helper_poc.source_files
       SET scan_state = target_state
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id;

    UPDATE finance_helper_poc.source_file_scan_jobs
       SET status = CASE WHEN p_verdict = 'error' THEN 'failed' ELSE 'completed' END,
           failure_code = p_failure_code,
           next_attempt_at = CASE WHEN p_verdict = 'error'
               THEN clock_timestamp() + interval '5 minutes' ELSE next_attempt_at END,
           lease_token = NULL,
           lease_expires_at = NULL,
           completed_at = CASE WHEN p_verdict = 'error' THEN NULL ELSE clock_timestamp() END
     WHERE organization_id = p_organization_id
       AND id = p_scan_job_id;

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT,
    TEXT, TIMESTAMPTZ, TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ,
    UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT,
    TEXT, TIMESTAMPTZ, TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ,
    UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT,
    TEXT, TIMESTAMPTZ, TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ,
    UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_scan_job(
    p_organization_id UUID,
    p_scan_job_id UUID,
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after IS NULL OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'scan retry metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_scan_jobs
       SET status = 'failed', failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after,
           lease_token = NULL, lease_expires_at = NULL, completed_at = NULL
     WHERE organization_id = p_organization_id
       AND id = p_scan_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_scan_job(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_scan_job(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_scan_job(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_scanner_worker;

COMMENT ON TABLE finance_helper_poc.source_file_scan_jobs IS
    'Scanner outbox. Claims expose only the exact immutable object metadata needed by the isolated worker; worker results are lease-fenced.';

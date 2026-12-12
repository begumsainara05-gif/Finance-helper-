-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Adds a narrowly privileged scan transition and durable object-deletion queue.
-- The functions consume evidence/provider receipts; they do not run a scanner or
-- delete objects themselves. External adapters remain disabled until approved.

CREATE ROLE finance_helper_file_lifecycle_owner
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
CREATE ROLE finance_helper_scanner_worker
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
CREATE ROLE finance_helper_retention_worker
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
CREATE ROLE finance_helper_compliance_officer
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;

GRANT USAGE ON SCHEMA finance_helper_poc
    TO finance_helper_file_lifecycle_owner,
       finance_helper_scanner_worker,
       finance_helper_retention_worker,
       finance_helper_compliance_officer;

ALTER TABLE finance_helper_poc.source_file_scan_attempts
    ADD COLUMN signature_database_updated_at TIMESTAMPTZ;

CREATE TABLE finance_helper_poc.source_file_legal_holds (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    source_file_id UUID NOT NULL,
    hold_reference_sha256 TEXT NOT NULL
        CHECK (hold_reference_sha256 ~ '^[0-9a-f]{64}$'),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'released')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    released_at TIMESTAMPTZ,
    FOREIGN KEY (organization_id, client_id, source_file_id)
        REFERENCES finance_helper_poc.source_files (organization_id, client_id, id),
    CHECK (
        (status = 'active' AND released_at IS NULL)
        OR (status = 'released' AND released_at IS NOT NULL)
    )
);
CREATE UNIQUE INDEX source_file_one_active_legal_hold_idx
    ON finance_helper_poc.source_file_legal_holds (organization_id, source_file_id)
    WHERE status = 'active';

CREATE TABLE finance_helper_poc.source_file_deletion_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    source_file_id UUID NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'blocked_legal_hold', 'failed', 'completed')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ,
    failure_code TEXT
        CHECK (failure_code IS NULL OR failure_code ~ '^[a-z0-9_]{1,64}$'),
    provider_receipt_sha256 TEXT
        CHECK (provider_receipt_sha256 IS NULL OR provider_receipt_sha256 ~ '^[0-9a-f]{64}$'),
    deleted_object_version TEXT,
    deleted_version_count INTEGER,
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
        (status = 'completed'
            AND completed_at IS NOT NULL
            AND provider_receipt_sha256 IS NOT NULL
            AND deleted_object_version IS NOT NULL
            AND deleted_version_count >= 1)
        OR
        (status <> 'completed' AND completed_at IS NULL)
    )
);
CREATE INDEX source_file_deletion_claim_idx
    ON finance_helper_poc.source_file_deletion_jobs (status, next_attempt_at, requested_at);

ALTER TABLE finance_helper_poc.source_file_legal_holds ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_helper_poc.source_file_legal_holds FORCE ROW LEVEL SECURITY;
ALTER TABLE finance_helper_poc.source_file_deletion_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_helper_poc.source_file_deletion_jobs FORCE ROW LEVEL SECURITY;

-- The owner is NOLOGIN and can be assumed only by the reviewed SECURITY DEFINER
-- routines below. It has no BYPASSRLS attribute. No application role receives
-- table privileges on either lifecycle table.
CREATE POLICY source_files_lifecycle_owner_all
    ON finance_helper_poc.source_files
    FOR ALL TO finance_helper_file_lifecycle_owner
    USING (true) WITH CHECK (true);
CREATE POLICY scan_attempts_lifecycle_owner_all
    ON finance_helper_poc.source_file_scan_attempts
    FOR ALL TO finance_helper_file_lifecycle_owner
    USING (true) WITH CHECK (true);
CREATE POLICY file_legal_holds_lifecycle_owner_all
    ON finance_helper_poc.source_file_legal_holds
    FOR ALL TO finance_helper_file_lifecycle_owner
    USING (true) WITH CHECK (true);
CREATE POLICY file_deletion_jobs_lifecycle_owner_all
    ON finance_helper_poc.source_file_deletion_jobs
    FOR ALL TO finance_helper_file_lifecycle_owner
    USING (true) WITH CHECK (true);

GRANT SELECT, UPDATE (scan_state)
    ON finance_helper_poc.source_files TO finance_helper_file_lifecycle_owner;
GRANT SELECT, INSERT
    ON finance_helper_poc.source_file_scan_attempts TO finance_helper_file_lifecycle_owner;
GRANT SELECT, INSERT, UPDATE
    ON finance_helper_poc.source_file_legal_holds,
       finance_helper_poc.source_file_deletion_jobs
    TO finance_helper_file_lifecycle_owner;

-- Only the SECURITY DEFINER lifecycle owner may pass the old quarantine-only
-- trigger. Normal app and worker roles cannot set a GUC to bypass this guard.
CREATE OR REPLACE FUNCTION finance_helper_poc.enforce_source_file_quarantine_only()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.scan_state <> 'quarantined' THEN
            RAISE EXCEPTION 'new source files must enter quarantine'
                USING ERRCODE = '55000';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.scan_state IS DISTINCT FROM OLD.scan_state
       AND current_user <> 'finance_helper_file_lifecycle_owner' THEN
        RAISE EXCEPTION
            'source-file scan-state transitions require the privileged lifecycle routine'
            USING ERRCODE = '55000';
    END IF;
    IF NEW.scan_state NOT IN ('quarantined', 'pending_scan', 'clean', 'rejected', 'deleted') THEN
        RAISE EXCEPTION 'invalid source-file lifecycle state'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION finance_helper_poc.enforce_source_file_quarantine_only() FROM PUBLIC;

CREATE FUNCTION finance_helper_poc.record_source_file_scan_result(
    p_organization_id UUID,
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
    next_attempt INTEGER;
    attempt_id UUID;
    target_state TEXT;
    current_time_utc TIMESTAMPTZ := clock_timestamp();
BEGIN
    IF p_organization_id IS NULL OR p_source_file_id IS NULL
       OR p_correlation_id IS NULL THEN
        RAISE EXCEPTION 'scan identity fields are required' USING ERRCODE = '22023';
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
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state NOT IN ('quarantined', 'pending_scan')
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

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.place_source_file_legal_hold(
    p_organization_id UUID,
    p_source_file_id UUID,
    p_hold_reference_sha256 TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_status TEXT;
    hold_id UUID;
BEGIN
    IF p_hold_reference_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'legal hold reference must be a SHA-256 digest' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id AND id = p_source_file_id FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state = 'deleted' THEN
        RAISE EXCEPTION 'source file is unavailable for a new legal hold' USING ERRCODE = 'P0002';
    END IF;
    SELECT status INTO job_status FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND source_file_id = p_source_file_id
     FOR UPDATE;
    IF job_status IN ('processing', 'completed') THEN
        RAISE EXCEPTION 'legal hold cannot be placed after object deletion has started'
            USING ERRCODE = '55000';
    END IF;
    INSERT INTO finance_helper_poc.source_file_legal_holds
        (organization_id, client_id, source_file_id, hold_reference_sha256)
    VALUES (p_organization_id, file_row.client_id, p_source_file_id, p_hold_reference_sha256)
    RETURNING id INTO hold_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'blocked_legal_hold', failure_code = 'legal_hold_active',
           next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id
       AND status IN ('queued', 'failed');
    RETURN hold_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.release_source_file_legal_hold(
    p_organization_id UUID,
    p_hold_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_id UUID;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_legal_holds
       SET status = 'released', released_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND id = p_hold_id
       AND status = 'active'
    RETURNING source_file_id INTO file_id;
    IF file_id IS NULL THEN
        RETURN false;
    END IF;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'queued', failure_code = NULL, next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = file_id
       AND status = 'blocked_legal_hold';
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(
    p_as_of TIMESTAMPTZ,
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
    IF p_as_of IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'retention enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    INSERT INTO finance_helper_poc.source_file_deletion_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT f.organization_id, f.client_id, f.id,
           CASE WHEN EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = f.organization_id
                  AND h.source_file_id = f.id
                  AND h.status = 'active'
           ) THEN 'blocked_legal_hold' ELSE 'queued' END
      FROM finance_helper_poc.source_files f
     WHERE f.retention_expires_at IS NOT NULL
       AND f.retention_expires_at <= p_as_of
       AND f.scan_state <> 'deleted'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs j
            WHERE j.organization_id = f.organization_id
              AND j.source_file_id = f.id
       )
     ORDER BY f.retention_expires_at, f.id
     LIMIT p_limit
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    UPDATE finance_helper_poc.source_file_deletion_jobs j
       SET status = 'queued', failure_code = NULL, next_attempt_at = p_as_of
     WHERE j.status = 'blocked_legal_hold'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
            WHERE h.organization_id = j.organization_id
              AND h.source_file_id = j.source_file_id
              AND h.status = 'active'
       );
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(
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
        RAISE EXCEPTION 'deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_deletion_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state <> 'deleted'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = j.organization_id
                  AND h.source_file_id = j.source_file_id
                  AND h.status = 'active'
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         LIMIT p_limit
         FOR UPDATE OF j SKIP LOCKED
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_deletion_jobs j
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
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_deletion(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_all_versions_deleted BOOLEAN,
    p_deleted_version_count INTEGER,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_deletion_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_legal_holds
         WHERE organization_id = p_organization_id
           AND source_file_id = job_row.source_file_id
           AND status = 'active'
    ) THEN
        UPDATE finance_helper_poc.source_file_deletion_jobs
           SET status = 'blocked_legal_hold', lease_token = NULL,
               lease_expires_at = NULL, failure_code = 'legal_hold_active'
         WHERE id = p_job_id;
        RETURN false;
    END IF;
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id
     FOR UPDATE;
    IF NOT FOUND OR p_deleted_object_version IS DISTINCT FROM file_row.storage_object_version
       OR p_all_versions_deleted IS DISTINCT FROM true
       OR p_deleted_version_count IS NULL OR p_deleted_version_count < 1
       OR p_provider_receipt_sha256 IS NULL
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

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
       OR p_max_signature_age <= interval '0'
       OR p_signature_database_updated_at < current_time_utc - p_max_signature_age THEN
        RAISE EXCEPTION 'scanner signatures are outside the approved freshness window'
            USING ERRCODE = '23514';
    END IF;
    IF p_started_at IS NULL OR p_completed_at IS NULL
       OR p_started_at > current_time_utc + interval '2 minutes'
       OR p_completed_at > current_time_utc + interval '2 minutes'
       OR p_completed_at < p_started_at
       OR p_max_scan_duration <= interval '0'
       OR p_completed_at - p_started_at > p_max_scan_duration THEN
        RAISE EXCEPTION 'scan timestamps or duration are outside policy'
            USING ERRCODE = '23514';
    END IF;

    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state NOT IN ('quarantined', 'pending_scan')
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

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.place_source_file_legal_hold(
    p_organization_id UUID,
    p_source_file_id UUID,
    p_hold_reference_sha256 TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_status TEXT;
    hold_id UUID;
BEGIN
    IF p_hold_reference_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'legal hold reference must be a SHA-256 digest' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id AND id = p_source_file_id FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state = 'deleted' THEN
        RAISE EXCEPTION 'source file is unavailable for a new legal hold' USING ERRCODE = 'P0002';
    END IF;
    SELECT status INTO job_status FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND source_file_id = p_source_file_id
     FOR UPDATE;
    IF job_status IN ('processing', 'completed') THEN
        RAISE EXCEPTION 'legal hold cannot be placed after object deletion has started'
            USING ERRCODE = '55000';
    END IF;
    INSERT INTO finance_helper_poc.source_file_legal_holds
        (organization_id, client_id, source_file_id, hold_reference_sha256)
    VALUES (p_organization_id, file_row.client_id, p_source_file_id, p_hold_reference_sha256)
    RETURNING id INTO hold_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'blocked_legal_hold', failure_code = 'legal_hold_active',
           next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id
       AND status IN ('queued', 'failed');
    RETURN hold_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.release_source_file_legal_hold(
    p_organization_id UUID,
    p_hold_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_id UUID;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_legal_holds
       SET status = 'released', released_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND id = p_hold_id
       AND status = 'active'
    RETURNING source_file_id INTO file_id;
    IF file_id IS NULL THEN
        RETURN false;
    END IF;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'queued', failure_code = NULL, next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = file_id
       AND status = 'blocked_legal_hold';
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(
    p_as_of TIMESTAMPTZ,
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
    IF p_as_of IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'retention enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    INSERT INTO finance_helper_poc.source_file_deletion_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT f.organization_id, f.client_id, f.id,
           CASE WHEN EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = f.organization_id
                  AND h.source_file_id = f.id
                  AND h.status = 'active'
           ) THEN 'blocked_legal_hold' ELSE 'queued' END
      FROM finance_helper_poc.source_files f
     WHERE f.retention_expires_at IS NOT NULL
       AND f.retention_expires_at <= p_as_of
       AND f.scan_state <> 'deleted'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs j
            WHERE j.organization_id = f.organization_id
              AND j.source_file_id = f.id
       )
     ORDER BY f.retention_expires_at, f.id
     LIMIT p_limit
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    UPDATE finance_helper_poc.source_file_deletion_jobs j
       SET status = 'queued', failure_code = NULL, next_attempt_at = p_as_of
     WHERE j.status = 'blocked_legal_hold'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
            WHERE h.organization_id = j.organization_id
              AND h.source_file_id = j.source_file_id
              AND h.status = 'active'
       );
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(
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
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_limit NOT BETWEEN 1 AND 100
       OR p_lease_duration <= interval '0'
       OR p_lease_duration > interval '30 minutes' THEN
        RAISE EXCEPTION 'deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_deletion_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state <> 'deleted'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = j.organization_id
                  AND h.source_file_id = j.source_file_id
                  AND h.status = 'active'
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         FOR UPDATE OF j SKIP LOCKED
         LIMIT p_limit
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_deletion_jobs j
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
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_deletion(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_all_versions_deleted BOOLEAN,
    p_deleted_version_count INTEGER,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_deletion_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_legal_holds
         WHERE organization_id = p_organization_id
           AND source_file_id = job_row.source_file_id
           AND status = 'active'
    ) THEN
        UPDATE finance_helper_poc.source_file_deletion_jobs
           SET status = 'blocked_legal_hold', lease_token = NULL,
               lease_expires_at = NULL, failure_code = 'legal_hold_active'
         WHERE id = p_job_id;
        RETURN false;
    END IF;
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id
     FOR UPDATE;
    IF NOT FOUND OR p_deleted_object_version IS DISTINCT FROM file_row.storage_object_version
       OR p_all_versions_deleted IS DISTINCT FROM true
       OR p_deleted_version_count IS NULL OR p_deleted_version_count < 1
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;
 THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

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
       OR p_max_signature_age <= interval '0'
       OR p_signature_database_updated_at < current_time_utc - p_max_signature_age THEN
        RAISE EXCEPTION 'scanner signatures are outside the approved freshness window'
            USING ERRCODE = '23514';
    END IF;
    IF p_started_at IS NULL OR p_completed_at IS NULL
       OR p_started_at > current_time_utc + interval '2 minutes'
       OR p_completed_at > current_time_utc + interval '2 minutes'
       OR p_completed_at < p_started_at
       OR p_max_scan_duration <= interval '0'
       OR p_completed_at - p_started_at > p_max_scan_duration THEN
        RAISE EXCEPTION 'scan timestamps or duration are outside policy'
            USING ERRCODE = '23514';
    END IF;

    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state NOT IN ('quarantined', 'pending_scan')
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

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.place_source_file_legal_hold(
    p_organization_id UUID,
    p_source_file_id UUID,
    p_hold_reference_sha256 TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_status TEXT;
    hold_id UUID;
BEGIN
    IF p_hold_reference_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'legal hold reference must be a SHA-256 digest' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id AND id = p_source_file_id FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state = 'deleted' THEN
        RAISE EXCEPTION 'source file is unavailable for a new legal hold' USING ERRCODE = 'P0002';
    END IF;
    SELECT status INTO job_status FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND source_file_id = p_source_file_id
     FOR UPDATE;
    IF job_status IN ('processing', 'completed') THEN
        RAISE EXCEPTION 'legal hold cannot be placed after object deletion has started'
            USING ERRCODE = '55000';
    END IF;
    INSERT INTO finance_helper_poc.source_file_legal_holds
        (organization_id, client_id, source_file_id, hold_reference_sha256)
    VALUES (p_organization_id, file_row.client_id, p_source_file_id, p_hold_reference_sha256)
    RETURNING id INTO hold_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'blocked_legal_hold', failure_code = 'legal_hold_active',
           next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id
       AND status IN ('queued', 'failed');
    RETURN hold_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.release_source_file_legal_hold(
    p_organization_id UUID,
    p_hold_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_id UUID;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_legal_holds
       SET status = 'released', released_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND id = p_hold_id
       AND status = 'active'
    RETURNING source_file_id INTO file_id;
    IF file_id IS NULL THEN
        RETURN false;
    END IF;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'queued', failure_code = NULL, next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = file_id
       AND status = 'blocked_legal_hold';
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(
    p_as_of TIMESTAMPTZ,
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
    IF p_as_of IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'retention enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    INSERT INTO finance_helper_poc.source_file_deletion_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT f.organization_id, f.client_id, f.id,
           CASE WHEN EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = f.organization_id
                  AND h.source_file_id = f.id
                  AND h.status = 'active'
           ) THEN 'blocked_legal_hold' ELSE 'queued' END
      FROM finance_helper_poc.source_files f
     WHERE f.retention_expires_at IS NOT NULL
       AND f.retention_expires_at <= p_as_of
       AND f.scan_state <> 'deleted'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs j
            WHERE j.organization_id = f.organization_id
              AND j.source_file_id = f.id
       )
     ORDER BY f.retention_expires_at, f.id
     LIMIT p_limit
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    UPDATE finance_helper_poc.source_file_deletion_jobs j
       SET status = 'queued', failure_code = NULL, next_attempt_at = p_as_of
     WHERE j.status = 'blocked_legal_hold'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
            WHERE h.organization_id = j.organization_id
              AND h.source_file_id = j.source_file_id
              AND h.status = 'active'
       );
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(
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
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_limit NOT BETWEEN 1 AND 100
       OR p_lease_duration <= interval '0'
       OR p_lease_duration > interval '30 minutes' THEN
        RAISE EXCEPTION 'deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_deletion_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state <> 'deleted'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = j.organization_id
                  AND h.source_file_id = j.source_file_id
                  AND h.status = 'active'
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         FOR UPDATE OF j SKIP LOCKED
         LIMIT p_limit
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_deletion_jobs j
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
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_deletion(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_all_versions_deleted BOOLEAN,
    p_deleted_version_count INTEGER,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_deletion_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_legal_holds
         WHERE organization_id = p_organization_id
           AND source_file_id = job_row.source_file_id
           AND status = 'active'
    ) THEN
        UPDATE finance_helper_poc.source_file_deletion_jobs
           SET status = 'blocked_legal_hold', lease_token = NULL,
               lease_expires_at = NULL, failure_code = 'legal_hold_active'
         WHERE id = p_job_id;
        RETURN false;
    END IF;
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id
     FOR UPDATE;
    IF NOT FOUND OR p_deleted_object_version IS DISTINCT FROM file_row.storage_object_version
       OR p_all_versions_deleted IS DISTINCT FROM true
       OR p_deleted_version_count IS NULL OR p_deleted_version_count < 1
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

       OR p_retry_after IS NULL OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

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
       OR p_max_signature_age <= interval '0'
       OR p_signature_database_updated_at < current_time_utc - p_max_signature_age THEN
        RAISE EXCEPTION 'scanner signatures are outside the approved freshness window'
            USING ERRCODE = '23514';
    END IF;
    IF p_started_at IS NULL OR p_completed_at IS NULL
       OR p_started_at > current_time_utc + interval '2 minutes'
       OR p_completed_at > current_time_utc + interval '2 minutes'
       OR p_completed_at < p_started_at
       OR p_max_scan_duration <= interval '0'
       OR p_completed_at - p_started_at > p_max_scan_duration THEN
        RAISE EXCEPTION 'scan timestamps or duration are outside policy'
            USING ERRCODE = '23514';
    END IF;

    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state NOT IN ('quarantined', 'pending_scan')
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

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.place_source_file_legal_hold(
    p_organization_id UUID,
    p_source_file_id UUID,
    p_hold_reference_sha256 TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_status TEXT;
    hold_id UUID;
BEGIN
    IF p_hold_reference_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'legal hold reference must be a SHA-256 digest' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id AND id = p_source_file_id FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state = 'deleted' THEN
        RAISE EXCEPTION 'source file is unavailable for a new legal hold' USING ERRCODE = 'P0002';
    END IF;
    SELECT status INTO job_status FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND source_file_id = p_source_file_id
     FOR UPDATE;
    IF job_status IN ('processing', 'completed') THEN
        RAISE EXCEPTION 'legal hold cannot be placed after object deletion has started'
            USING ERRCODE = '55000';
    END IF;
    INSERT INTO finance_helper_poc.source_file_legal_holds
        (organization_id, client_id, source_file_id, hold_reference_sha256)
    VALUES (p_organization_id, file_row.client_id, p_source_file_id, p_hold_reference_sha256)
    RETURNING id INTO hold_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'blocked_legal_hold', failure_code = 'legal_hold_active',
           next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id
       AND status IN ('queued', 'failed');
    RETURN hold_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.release_source_file_legal_hold(
    p_organization_id UUID,
    p_hold_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_id UUID;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_legal_holds
       SET status = 'released', released_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND id = p_hold_id
       AND status = 'active'
    RETURNING source_file_id INTO file_id;
    IF file_id IS NULL THEN
        RETURN false;
    END IF;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'queued', failure_code = NULL, next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = file_id
       AND status = 'blocked_legal_hold';
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(
    p_as_of TIMESTAMPTZ,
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
    IF p_as_of IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'retention enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    INSERT INTO finance_helper_poc.source_file_deletion_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT f.organization_id, f.client_id, f.id,
           CASE WHEN EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = f.organization_id
                  AND h.source_file_id = f.id
                  AND h.status = 'active'
           ) THEN 'blocked_legal_hold' ELSE 'queued' END
      FROM finance_helper_poc.source_files f
     WHERE f.retention_expires_at IS NOT NULL
       AND f.retention_expires_at <= p_as_of
       AND f.scan_state <> 'deleted'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs j
            WHERE j.organization_id = f.organization_id
              AND j.source_file_id = f.id
       )
     ORDER BY f.retention_expires_at, f.id
     LIMIT p_limit
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    UPDATE finance_helper_poc.source_file_deletion_jobs j
       SET status = 'queued', failure_code = NULL, next_attempt_at = p_as_of
     WHERE j.status = 'blocked_legal_hold'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
            WHERE h.organization_id = j.organization_id
              AND h.source_file_id = j.source_file_id
              AND h.status = 'active'
       );
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(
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
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_limit NOT BETWEEN 1 AND 100
       OR p_lease_duration <= interval '0'
       OR p_lease_duration > interval '30 minutes' THEN
        RAISE EXCEPTION 'deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_deletion_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state <> 'deleted'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = j.organization_id
                  AND h.source_file_id = j.source_file_id
                  AND h.status = 'active'
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         FOR UPDATE OF j SKIP LOCKED
         LIMIT p_limit
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_deletion_jobs j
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
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_deletion(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_all_versions_deleted BOOLEAN,
    p_deleted_version_count INTEGER,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_deletion_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_legal_holds
         WHERE organization_id = p_organization_id
           AND source_file_id = job_row.source_file_id
           AND status = 'active'
    ) THEN
        UPDATE finance_helper_poc.source_file_deletion_jobs
           SET status = 'blocked_legal_hold', lease_token = NULL,
               lease_expires_at = NULL, failure_code = 'legal_hold_active'
         WHERE id = p_job_id;
        RETURN false;
    END IF;
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id
     FOR UPDATE;
    IF NOT FOUND OR p_deleted_object_version IS DISTINCT FROM file_row.storage_object_version
       OR p_all_versions_deleted IS DISTINCT FROM true
       OR p_deleted_version_count IS NULL OR p_deleted_version_count < 1
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;
 THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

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
       OR p_max_signature_age <= interval '0'
       OR p_signature_database_updated_at < current_time_utc - p_max_signature_age THEN
        RAISE EXCEPTION 'scanner signatures are outside the approved freshness window'
            USING ERRCODE = '23514';
    END IF;
    IF p_started_at IS NULL OR p_completed_at IS NULL
       OR p_started_at > current_time_utc + interval '2 minutes'
       OR p_completed_at > current_time_utc + interval '2 minutes'
       OR p_completed_at < p_started_at
       OR p_max_scan_duration <= interval '0'
       OR p_completed_at - p_started_at > p_max_scan_duration THEN
        RAISE EXCEPTION 'scan timestamps or duration are outside policy'
            USING ERRCODE = '23514';
    END IF;

    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state NOT IN ('quarantined', 'pending_scan')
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

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.place_source_file_legal_hold(
    p_organization_id UUID,
    p_source_file_id UUID,
    p_hold_reference_sha256 TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_status TEXT;
    hold_id UUID;
BEGIN
    IF p_hold_reference_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'legal hold reference must be a SHA-256 digest' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id AND id = p_source_file_id FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state = 'deleted' THEN
        RAISE EXCEPTION 'source file is unavailable for a new legal hold' USING ERRCODE = 'P0002';
    END IF;
    SELECT status INTO job_status FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND source_file_id = p_source_file_id
     FOR UPDATE;
    IF job_status IN ('processing', 'completed') THEN
        RAISE EXCEPTION 'legal hold cannot be placed after object deletion has started'
            USING ERRCODE = '55000';
    END IF;
    INSERT INTO finance_helper_poc.source_file_legal_holds
        (organization_id, client_id, source_file_id, hold_reference_sha256)
    VALUES (p_organization_id, file_row.client_id, p_source_file_id, p_hold_reference_sha256)
    RETURNING id INTO hold_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'blocked_legal_hold', failure_code = 'legal_hold_active',
           next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id
       AND status IN ('queued', 'failed');
    RETURN hold_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.release_source_file_legal_hold(
    p_organization_id UUID,
    p_hold_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_id UUID;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_legal_holds
       SET status = 'released', released_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND id = p_hold_id
       AND status = 'active'
    RETURNING source_file_id INTO file_id;
    IF file_id IS NULL THEN
        RETURN false;
    END IF;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'queued', failure_code = NULL, next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = file_id
       AND status = 'blocked_legal_hold';
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(
    p_as_of TIMESTAMPTZ,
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
    IF p_as_of IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'retention enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    INSERT INTO finance_helper_poc.source_file_deletion_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT f.organization_id, f.client_id, f.id,
           CASE WHEN EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = f.organization_id
                  AND h.source_file_id = f.id
                  AND h.status = 'active'
           ) THEN 'blocked_legal_hold' ELSE 'queued' END
      FROM finance_helper_poc.source_files f
     WHERE f.retention_expires_at IS NOT NULL
       AND f.retention_expires_at <= p_as_of
       AND f.scan_state <> 'deleted'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs j
            WHERE j.organization_id = f.organization_id
              AND j.source_file_id = f.id
       )
     ORDER BY f.retention_expires_at, f.id
     LIMIT p_limit
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    UPDATE finance_helper_poc.source_file_deletion_jobs j
       SET status = 'queued', failure_code = NULL, next_attempt_at = p_as_of
     WHERE j.status = 'blocked_legal_hold'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
            WHERE h.organization_id = j.organization_id
              AND h.source_file_id = j.source_file_id
              AND h.status = 'active'
       );
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(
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
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_limit NOT BETWEEN 1 AND 100
       OR p_lease_duration <= interval '0'
       OR p_lease_duration > interval '30 minutes' THEN
        RAISE EXCEPTION 'deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_deletion_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state <> 'deleted'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = j.organization_id
                  AND h.source_file_id = j.source_file_id
                  AND h.status = 'active'
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         FOR UPDATE OF j SKIP LOCKED
         LIMIT p_limit
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_deletion_jobs j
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
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_deletion(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_all_versions_deleted BOOLEAN,
    p_deleted_version_count INTEGER,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_deletion_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_legal_holds
         WHERE organization_id = p_organization_id
           AND source_file_id = job_row.source_file_id
           AND status = 'active'
    ) THEN
        UPDATE finance_helper_poc.source_file_deletion_jobs
           SET status = 'blocked_legal_hold', lease_token = NULL,
               lease_expires_at = NULL, failure_code = 'legal_hold_active'
         WHERE id = p_job_id;
        RETURN false;
    END IF;
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id
     FOR UPDATE;
    IF NOT FOUND OR p_deleted_object_version IS DISTINCT FROM file_row.storage_object_version
       OR p_all_versions_deleted IS DISTINCT FROM true
       OR p_deleted_version_count IS NULL OR p_deleted_version_count < 1
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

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
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state NOT IN ('quarantined', 'pending_scan')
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

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.place_source_file_legal_hold(
    p_organization_id UUID,
    p_source_file_id UUID,
    p_hold_reference_sha256 TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_status TEXT;
    hold_id UUID;
BEGIN
    IF p_hold_reference_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'legal hold reference must be a SHA-256 digest' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id AND id = p_source_file_id FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state = 'deleted' THEN
        RAISE EXCEPTION 'source file is unavailable for a new legal hold' USING ERRCODE = 'P0002';
    END IF;
    SELECT status INTO job_status FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND source_file_id = p_source_file_id
     FOR UPDATE;
    IF job_status IN ('processing', 'completed') THEN
        RAISE EXCEPTION 'legal hold cannot be placed after object deletion has started'
            USING ERRCODE = '55000';
    END IF;
    INSERT INTO finance_helper_poc.source_file_legal_holds
        (organization_id, client_id, source_file_id, hold_reference_sha256)
    VALUES (p_organization_id, file_row.client_id, p_source_file_id, p_hold_reference_sha256)
    RETURNING id INTO hold_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'blocked_legal_hold', failure_code = 'legal_hold_active',
           next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id
       AND status IN ('queued', 'failed');
    RETURN hold_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.release_source_file_legal_hold(
    p_organization_id UUID,
    p_hold_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_id UUID;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_legal_holds
       SET status = 'released', released_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND id = p_hold_id
       AND status = 'active'
    RETURNING source_file_id INTO file_id;
    IF file_id IS NULL THEN
        RETURN false;
    END IF;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'queued', failure_code = NULL, next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = file_id
       AND status = 'blocked_legal_hold';
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(
    p_as_of TIMESTAMPTZ,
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
    IF p_as_of IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'retention enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    INSERT INTO finance_helper_poc.source_file_deletion_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT f.organization_id, f.client_id, f.id,
           CASE WHEN EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = f.organization_id
                  AND h.source_file_id = f.id
                  AND h.status = 'active'
           ) THEN 'blocked_legal_hold' ELSE 'queued' END
      FROM finance_helper_poc.source_files f
     WHERE f.retention_expires_at IS NOT NULL
       AND f.retention_expires_at <= p_as_of
       AND f.scan_state <> 'deleted'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs j
            WHERE j.organization_id = f.organization_id
              AND j.source_file_id = f.id
       )
     ORDER BY f.retention_expires_at, f.id
     LIMIT p_limit
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    UPDATE finance_helper_poc.source_file_deletion_jobs j
       SET status = 'queued', failure_code = NULL, next_attempt_at = p_as_of
     WHERE j.status = 'blocked_legal_hold'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
            WHERE h.organization_id = j.organization_id
              AND h.source_file_id = j.source_file_id
              AND h.status = 'active'
       );
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(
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
        RAISE EXCEPTION 'deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_deletion_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state <> 'deleted'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = j.organization_id
                  AND h.source_file_id = j.source_file_id
                  AND h.status = 'active'
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         LIMIT p_limit
         FOR UPDATE OF j SKIP LOCKED
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_deletion_jobs j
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
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_deletion(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_all_versions_deleted BOOLEAN,
    p_deleted_version_count INTEGER,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_deletion_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_legal_holds
         WHERE organization_id = p_organization_id
           AND source_file_id = job_row.source_file_id
           AND status = 'active'
    ) THEN
        UPDATE finance_helper_poc.source_file_deletion_jobs
           SET status = 'blocked_legal_hold', lease_token = NULL,
               lease_expires_at = NULL, failure_code = 'legal_hold_active'
         WHERE id = p_job_id;
        RETURN false;
    END IF;
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id
     FOR UPDATE;
    IF NOT FOUND OR p_deleted_object_version IS DISTINCT FROM file_row.storage_object_version
       OR p_all_versions_deleted IS DISTINCT FROM true
       OR p_deleted_version_count IS NULL OR p_deleted_version_count < 1
       OR p_provider_receipt_sha256 IS NULL
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64} THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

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
       OR p_max_signature_age <= interval '0'
       OR p_signature_database_updated_at < current_time_utc - p_max_signature_age THEN
        RAISE EXCEPTION 'scanner signatures are outside the approved freshness window'
            USING ERRCODE = '23514';
    END IF;
    IF p_started_at IS NULL OR p_completed_at IS NULL
       OR p_started_at > current_time_utc + interval '2 minutes'
       OR p_completed_at > current_time_utc + interval '2 minutes'
       OR p_completed_at < p_started_at
       OR p_max_scan_duration <= interval '0'
       OR p_completed_at - p_started_at > p_max_scan_duration THEN
        RAISE EXCEPTION 'scan timestamps or duration are outside policy'
            USING ERRCODE = '23514';
    END IF;

    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state NOT IN ('quarantined', 'pending_scan')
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

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.place_source_file_legal_hold(
    p_organization_id UUID,
    p_source_file_id UUID,
    p_hold_reference_sha256 TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_status TEXT;
    hold_id UUID;
BEGIN
    IF p_hold_reference_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'legal hold reference must be a SHA-256 digest' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id AND id = p_source_file_id FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state = 'deleted' THEN
        RAISE EXCEPTION 'source file is unavailable for a new legal hold' USING ERRCODE = 'P0002';
    END IF;
    SELECT status INTO job_status FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND source_file_id = p_source_file_id
     FOR UPDATE;
    IF job_status IN ('processing', 'completed') THEN
        RAISE EXCEPTION 'legal hold cannot be placed after object deletion has started'
            USING ERRCODE = '55000';
    END IF;
    INSERT INTO finance_helper_poc.source_file_legal_holds
        (organization_id, client_id, source_file_id, hold_reference_sha256)
    VALUES (p_organization_id, file_row.client_id, p_source_file_id, p_hold_reference_sha256)
    RETURNING id INTO hold_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'blocked_legal_hold', failure_code = 'legal_hold_active',
           next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id
       AND status IN ('queued', 'failed');
    RETURN hold_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.release_source_file_legal_hold(
    p_organization_id UUID,
    p_hold_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_id UUID;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_legal_holds
       SET status = 'released', released_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND id = p_hold_id
       AND status = 'active'
    RETURNING source_file_id INTO file_id;
    IF file_id IS NULL THEN
        RETURN false;
    END IF;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'queued', failure_code = NULL, next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = file_id
       AND status = 'blocked_legal_hold';
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(
    p_as_of TIMESTAMPTZ,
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
    IF p_as_of IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'retention enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    INSERT INTO finance_helper_poc.source_file_deletion_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT f.organization_id, f.client_id, f.id,
           CASE WHEN EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = f.organization_id
                  AND h.source_file_id = f.id
                  AND h.status = 'active'
           ) THEN 'blocked_legal_hold' ELSE 'queued' END
      FROM finance_helper_poc.source_files f
     WHERE f.retention_expires_at IS NOT NULL
       AND f.retention_expires_at <= p_as_of
       AND f.scan_state <> 'deleted'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs j
            WHERE j.organization_id = f.organization_id
              AND j.source_file_id = f.id
       )
     ORDER BY f.retention_expires_at, f.id
     LIMIT p_limit
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    UPDATE finance_helper_poc.source_file_deletion_jobs j
       SET status = 'queued', failure_code = NULL, next_attempt_at = p_as_of
     WHERE j.status = 'blocked_legal_hold'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
            WHERE h.organization_id = j.organization_id
              AND h.source_file_id = j.source_file_id
              AND h.status = 'active'
       );
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(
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
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_limit NOT BETWEEN 1 AND 100
       OR p_lease_duration <= interval '0'
       OR p_lease_duration > interval '30 minutes' THEN
        RAISE EXCEPTION 'deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_deletion_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state <> 'deleted'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = j.organization_id
                  AND h.source_file_id = j.source_file_id
                  AND h.status = 'active'
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         FOR UPDATE OF j SKIP LOCKED
         LIMIT p_limit
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_deletion_jobs j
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
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_deletion(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_all_versions_deleted BOOLEAN,
    p_deleted_version_count INTEGER,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_deletion_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_legal_holds
         WHERE organization_id = p_organization_id
           AND source_file_id = job_row.source_file_id
           AND status = 'active'
    ) THEN
        UPDATE finance_helper_poc.source_file_deletion_jobs
           SET status = 'blocked_legal_hold', lease_token = NULL,
               lease_expires_at = NULL, failure_code = 'legal_hold_active'
         WHERE id = p_job_id;
        RETURN false;
    END IF;
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id
     FOR UPDATE;
    IF NOT FOUND OR p_deleted_object_version IS DISTINCT FROM file_row.storage_object_version
       OR p_all_versions_deleted IS DISTINCT FROM true
       OR p_deleted_version_count IS NULL OR p_deleted_version_count < 1
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;
 THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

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
       OR p_max_signature_age <= interval '0'
       OR p_signature_database_updated_at < current_time_utc - p_max_signature_age THEN
        RAISE EXCEPTION 'scanner signatures are outside the approved freshness window'
            USING ERRCODE = '23514';
    END IF;
    IF p_started_at IS NULL OR p_completed_at IS NULL
       OR p_started_at > current_time_utc + interval '2 minutes'
       OR p_completed_at > current_time_utc + interval '2 minutes'
       OR p_completed_at < p_started_at
       OR p_max_scan_duration <= interval '0'
       OR p_completed_at - p_started_at > p_max_scan_duration THEN
        RAISE EXCEPTION 'scan timestamps or duration are outside policy'
            USING ERRCODE = '23514';
    END IF;

    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state NOT IN ('quarantined', 'pending_scan')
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

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.place_source_file_legal_hold(
    p_organization_id UUID,
    p_source_file_id UUID,
    p_hold_reference_sha256 TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_status TEXT;
    hold_id UUID;
BEGIN
    IF p_hold_reference_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'legal hold reference must be a SHA-256 digest' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id AND id = p_source_file_id FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state = 'deleted' THEN
        RAISE EXCEPTION 'source file is unavailable for a new legal hold' USING ERRCODE = 'P0002';
    END IF;
    SELECT status INTO job_status FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND source_file_id = p_source_file_id
     FOR UPDATE;
    IF job_status IN ('processing', 'completed') THEN
        RAISE EXCEPTION 'legal hold cannot be placed after object deletion has started'
            USING ERRCODE = '55000';
    END IF;
    INSERT INTO finance_helper_poc.source_file_legal_holds
        (organization_id, client_id, source_file_id, hold_reference_sha256)
    VALUES (p_organization_id, file_row.client_id, p_source_file_id, p_hold_reference_sha256)
    RETURNING id INTO hold_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'blocked_legal_hold', failure_code = 'legal_hold_active',
           next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id
       AND status IN ('queued', 'failed');
    RETURN hold_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.release_source_file_legal_hold(
    p_organization_id UUID,
    p_hold_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_id UUID;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_legal_holds
       SET status = 'released', released_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND id = p_hold_id
       AND status = 'active'
    RETURNING source_file_id INTO file_id;
    IF file_id IS NULL THEN
        RETURN false;
    END IF;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'queued', failure_code = NULL, next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = file_id
       AND status = 'blocked_legal_hold';
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(
    p_as_of TIMESTAMPTZ,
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
    IF p_as_of IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'retention enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    INSERT INTO finance_helper_poc.source_file_deletion_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT f.organization_id, f.client_id, f.id,
           CASE WHEN EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = f.organization_id
                  AND h.source_file_id = f.id
                  AND h.status = 'active'
           ) THEN 'blocked_legal_hold' ELSE 'queued' END
      FROM finance_helper_poc.source_files f
     WHERE f.retention_expires_at IS NOT NULL
       AND f.retention_expires_at <= p_as_of
       AND f.scan_state <> 'deleted'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs j
            WHERE j.organization_id = f.organization_id
              AND j.source_file_id = f.id
       )
     ORDER BY f.retention_expires_at, f.id
     LIMIT p_limit
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    UPDATE finance_helper_poc.source_file_deletion_jobs j
       SET status = 'queued', failure_code = NULL, next_attempt_at = p_as_of
     WHERE j.status = 'blocked_legal_hold'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
            WHERE h.organization_id = j.organization_id
              AND h.source_file_id = j.source_file_id
              AND h.status = 'active'
       );
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(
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
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_limit NOT BETWEEN 1 AND 100
       OR p_lease_duration <= interval '0'
       OR p_lease_duration > interval '30 minutes' THEN
        RAISE EXCEPTION 'deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_deletion_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state <> 'deleted'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = j.organization_id
                  AND h.source_file_id = j.source_file_id
                  AND h.status = 'active'
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         FOR UPDATE OF j SKIP LOCKED
         LIMIT p_limit
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_deletion_jobs j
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
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_deletion(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_all_versions_deleted BOOLEAN,
    p_deleted_version_count INTEGER,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_deletion_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_legal_holds
         WHERE organization_id = p_organization_id
           AND source_file_id = job_row.source_file_id
           AND status = 'active'
    ) THEN
        UPDATE finance_helper_poc.source_file_deletion_jobs
           SET status = 'blocked_legal_hold', lease_token = NULL,
               lease_expires_at = NULL, failure_code = 'legal_hold_active'
         WHERE id = p_job_id;
        RETURN false;
    END IF;
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id
     FOR UPDATE;
    IF NOT FOUND OR p_deleted_object_version IS DISTINCT FROM file_row.storage_object_version
       OR p_all_versions_deleted IS DISTINCT FROM true
       OR p_deleted_version_count IS NULL OR p_deleted_version_count < 1
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

       OR p_retry_after IS NULL OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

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
       OR p_max_signature_age <= interval '0'
       OR p_signature_database_updated_at < current_time_utc - p_max_signature_age THEN
        RAISE EXCEPTION 'scanner signatures are outside the approved freshness window'
            USING ERRCODE = '23514';
    END IF;
    IF p_started_at IS NULL OR p_completed_at IS NULL
       OR p_started_at > current_time_utc + interval '2 minutes'
       OR p_completed_at > current_time_utc + interval '2 minutes'
       OR p_completed_at < p_started_at
       OR p_max_scan_duration <= interval '0'
       OR p_completed_at - p_started_at > p_max_scan_duration THEN
        RAISE EXCEPTION 'scan timestamps or duration are outside policy'
            USING ERRCODE = '23514';
    END IF;

    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state NOT IN ('quarantined', 'pending_scan')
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

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.place_source_file_legal_hold(
    p_organization_id UUID,
    p_source_file_id UUID,
    p_hold_reference_sha256 TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_status TEXT;
    hold_id UUID;
BEGIN
    IF p_hold_reference_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'legal hold reference must be a SHA-256 digest' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id AND id = p_source_file_id FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state = 'deleted' THEN
        RAISE EXCEPTION 'source file is unavailable for a new legal hold' USING ERRCODE = 'P0002';
    END IF;
    SELECT status INTO job_status FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND source_file_id = p_source_file_id
     FOR UPDATE;
    IF job_status IN ('processing', 'completed') THEN
        RAISE EXCEPTION 'legal hold cannot be placed after object deletion has started'
            USING ERRCODE = '55000';
    END IF;
    INSERT INTO finance_helper_poc.source_file_legal_holds
        (organization_id, client_id, source_file_id, hold_reference_sha256)
    VALUES (p_organization_id, file_row.client_id, p_source_file_id, p_hold_reference_sha256)
    RETURNING id INTO hold_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'blocked_legal_hold', failure_code = 'legal_hold_active',
           next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id
       AND status IN ('queued', 'failed');
    RETURN hold_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.release_source_file_legal_hold(
    p_organization_id UUID,
    p_hold_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_id UUID;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_legal_holds
       SET status = 'released', released_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND id = p_hold_id
       AND status = 'active'
    RETURNING source_file_id INTO file_id;
    IF file_id IS NULL THEN
        RETURN false;
    END IF;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'queued', failure_code = NULL, next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = file_id
       AND status = 'blocked_legal_hold';
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(
    p_as_of TIMESTAMPTZ,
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
    IF p_as_of IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'retention enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    INSERT INTO finance_helper_poc.source_file_deletion_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT f.organization_id, f.client_id, f.id,
           CASE WHEN EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = f.organization_id
                  AND h.source_file_id = f.id
                  AND h.status = 'active'
           ) THEN 'blocked_legal_hold' ELSE 'queued' END
      FROM finance_helper_poc.source_files f
     WHERE f.retention_expires_at IS NOT NULL
       AND f.retention_expires_at <= p_as_of
       AND f.scan_state <> 'deleted'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs j
            WHERE j.organization_id = f.organization_id
              AND j.source_file_id = f.id
       )
     ORDER BY f.retention_expires_at, f.id
     LIMIT p_limit
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    UPDATE finance_helper_poc.source_file_deletion_jobs j
       SET status = 'queued', failure_code = NULL, next_attempt_at = p_as_of
     WHERE j.status = 'blocked_legal_hold'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
            WHERE h.organization_id = j.organization_id
              AND h.source_file_id = j.source_file_id
              AND h.status = 'active'
       );
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(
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
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_limit NOT BETWEEN 1 AND 100
       OR p_lease_duration <= interval '0'
       OR p_lease_duration > interval '30 minutes' THEN
        RAISE EXCEPTION 'deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_deletion_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state <> 'deleted'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = j.organization_id
                  AND h.source_file_id = j.source_file_id
                  AND h.status = 'active'
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         FOR UPDATE OF j SKIP LOCKED
         LIMIT p_limit
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_deletion_jobs j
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
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_deletion(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_all_versions_deleted BOOLEAN,
    p_deleted_version_count INTEGER,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_deletion_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_legal_holds
         WHERE organization_id = p_organization_id
           AND source_file_id = job_row.source_file_id
           AND status = 'active'
    ) THEN
        UPDATE finance_helper_poc.source_file_deletion_jobs
           SET status = 'blocked_legal_hold', lease_token = NULL,
               lease_expires_at = NULL, failure_code = 'legal_hold_active'
         WHERE id = p_job_id;
        RETURN false;
    END IF;
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id
     FOR UPDATE;
    IF NOT FOUND OR p_deleted_object_version IS DISTINCT FROM file_row.storage_object_version
       OR p_all_versions_deleted IS DISTINCT FROM true
       OR p_deleted_version_count IS NULL OR p_deleted_version_count < 1
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;
 THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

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
       OR p_max_signature_age <= interval '0'
       OR p_signature_database_updated_at < current_time_utc - p_max_signature_age THEN
        RAISE EXCEPTION 'scanner signatures are outside the approved freshness window'
            USING ERRCODE = '23514';
    END IF;
    IF p_started_at IS NULL OR p_completed_at IS NULL
       OR p_started_at > current_time_utc + interval '2 minutes'
       OR p_completed_at > current_time_utc + interval '2 minutes'
       OR p_completed_at < p_started_at
       OR p_max_scan_duration <= interval '0'
       OR p_completed_at - p_started_at > p_max_scan_duration THEN
        RAISE EXCEPTION 'scan timestamps or duration are outside policy'
            USING ERRCODE = '23514';
    END IF;

    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = p_source_file_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'source file is unavailable for scanning' USING ERRCODE = 'P0002';
    END IF;
    IF file_row.scan_state NOT IN ('quarantined', 'pending_scan')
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

    RETURN attempt_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_source_file_scan_result(
    UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TIMESTAMPTZ,
    TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, UUID, INTERVAL, INTERVAL
) TO finance_helper_scanner_worker;

CREATE FUNCTION finance_helper_poc.place_source_file_legal_hold(
    p_organization_id UUID,
    p_source_file_id UUID,
    p_hold_reference_sha256 TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_row finance_helper_poc.source_files%ROWTYPE;
    job_status TEXT;
    hold_id UUID;
BEGIN
    IF p_hold_reference_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'legal hold reference must be a SHA-256 digest' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO file_row FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id AND id = p_source_file_id FOR UPDATE;
    IF NOT FOUND OR file_row.scan_state = 'deleted' THEN
        RAISE EXCEPTION 'source file is unavailable for a new legal hold' USING ERRCODE = 'P0002';
    END IF;
    SELECT status INTO job_status FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND source_file_id = p_source_file_id
     FOR UPDATE;
    IF job_status IN ('processing', 'completed') THEN
        RAISE EXCEPTION 'legal hold cannot be placed after object deletion has started'
            USING ERRCODE = '55000';
    END IF;
    INSERT INTO finance_helper_poc.source_file_legal_holds
        (organization_id, client_id, source_file_id, hold_reference_sha256)
    VALUES (p_organization_id, file_row.client_id, p_source_file_id, p_hold_reference_sha256)
    RETURNING id INTO hold_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'blocked_legal_hold', failure_code = 'legal_hold_active',
           next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = p_source_file_id
       AND status IN ('queued', 'failed');
    RETURN hold_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.place_source_file_legal_hold(UUID, UUID, TEXT)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.release_source_file_legal_hold(
    p_organization_id UUID,
    p_hold_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    file_id UUID;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_legal_holds
       SET status = 'released', released_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND id = p_hold_id
       AND status = 'active'
    RETURNING source_file_id INTO file_id;
    IF file_id IS NULL THEN
        RETURN false;
    END IF;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'queued', failure_code = NULL, next_attempt_at = clock_timestamp()
     WHERE organization_id = p_organization_id
       AND source_file_id = file_id
       AND status = 'blocked_legal_hold';
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.release_source_file_legal_hold(UUID, UUID)
    TO finance_helper_compliance_officer;

CREATE FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(
    p_as_of TIMESTAMPTZ,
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
    IF p_as_of IS NULL OR p_limit NOT BETWEEN 1 AND 5000 THEN
        RAISE EXCEPTION 'retention enqueue bounds are invalid' USING ERRCODE = '22023';
    END IF;
    INSERT INTO finance_helper_poc.source_file_deletion_jobs
        (organization_id, client_id, source_file_id, status)
    SELECT f.organization_id, f.client_id, f.id,
           CASE WHEN EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = f.organization_id
                  AND h.source_file_id = f.id
                  AND h.status = 'active'
           ) THEN 'blocked_legal_hold' ELSE 'queued' END
      FROM finance_helper_poc.source_files f
     WHERE f.retention_expires_at IS NOT NULL
       AND f.retention_expires_at <= p_as_of
       AND f.scan_state <> 'deleted'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_deletion_jobs j
            WHERE j.organization_id = f.organization_id
              AND j.source_file_id = f.id
       )
     ORDER BY f.retention_expires_at, f.id
     LIMIT p_limit
    ON CONFLICT (organization_id, source_file_id) DO NOTHING;
    GET DIAGNOSTICS inserted_count = ROW_COUNT;

    UPDATE finance_helper_poc.source_file_deletion_jobs j
       SET status = 'queued', failure_code = NULL, next_attempt_at = p_as_of
     WHERE j.status = 'blocked_legal_hold'
       AND NOT EXISTS (
           SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
            WHERE h.organization_id = j.organization_id
              AND h.source_file_id = j.source_file_id
              AND h.status = 'active'
       );
    RETURN inserted_count;
END;
$$;
ALTER FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.enqueue_expired_source_file_deletions(TIMESTAMPTZ, INTEGER)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(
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
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    IF p_limit NOT BETWEEN 1 AND 100
       OR p_lease_duration <= interval '0'
       OR p_lease_duration > interval '30 minutes' THEN
        RAISE EXCEPTION 'deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.source_file_deletion_jobs j
          JOIN finance_helper_poc.source_files f
            ON f.organization_id = j.organization_id
           AND f.client_id = j.client_id
           AND f.id = j.source_file_id
         WHERE (
             (j.status IN ('queued', 'failed') AND j.next_attempt_at <= clock_timestamp())
             OR (j.status = 'processing' AND j.lease_expires_at < clock_timestamp())
         )
           AND f.scan_state <> 'deleted'
           AND NOT EXISTS (
               SELECT 1 FROM finance_helper_poc.source_file_legal_holds h
                WHERE h.organization_id = j.organization_id
                  AND h.source_file_id = j.source_file_id
                  AND h.status = 'active'
           )
         ORDER BY j.next_attempt_at, j.requested_at, j.id
         FOR UPDATE OF j SKIP LOCKED
         LIMIT p_limit
    ), claimed AS (
        UPDATE finance_helper_poc.source_file_deletion_jobs j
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
           c.lease_token, c.lease_expires_at
      FROM claimed c
      JOIN finance_helper_poc.source_files f
        ON f.organization_id = c.organization_id
       AND f.client_id = c.client_id
       AND f.id = c.source_file_id;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_source_file_deletion_jobs(INTEGER, INTERVAL)
    TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.complete_source_file_deletion(
    p_organization_id UUID,
    p_job_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_all_versions_deleted BOOLEAN,
    p_deleted_version_count INTEGER,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    job_row finance_helper_poc.source_file_deletion_jobs%ROWTYPE;
    file_row finance_helper_poc.source_files%ROWTYPE;
BEGIN
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    SELECT * INTO job_row
      FROM finance_helper_poc.source_file_deletion_jobs
     WHERE organization_id = p_organization_id AND id = p_job_id
     FOR UPDATE;
    IF NOT FOUND OR job_row.status <> 'processing'
       OR job_row.lease_token IS DISTINCT FROM p_lease_token
       OR job_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_legal_holds
         WHERE organization_id = p_organization_id
           AND source_file_id = job_row.source_file_id
           AND status = 'active'
    ) THEN
        UPDATE finance_helper_poc.source_file_deletion_jobs
           SET status = 'blocked_legal_hold', lease_token = NULL,
               lease_expires_at = NULL, failure_code = 'legal_hold_active'
         WHERE id = p_job_id;
        RETURN false;
    END IF;
    SELECT * INTO file_row
      FROM finance_helper_poc.source_files
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id
     FOR UPDATE;
    IF NOT FOUND OR p_deleted_object_version IS DISTINCT FROM file_row.storage_object_version
       OR p_all_versions_deleted IS DISTINCT FROM true
       OR p_deleted_version_count IS NULL OR p_deleted_version_count < 1
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.source_files
       SET scan_state = 'deleted'
     WHERE organization_id = p_organization_id
       AND id = job_row.source_file_id;
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'completed', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           deleted_object_version = p_deleted_object_version,
           deleted_version_count = p_deleted_version_count,
           completed_at = clock_timestamp(), failure_code = NULL
     WHERE id = p_job_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_source_file_deletion(
    UUID, UUID, UUID, TEXT, BOOLEAN, INTEGER, TEXT
) TO finance_helper_retention_worker;

CREATE FUNCTION finance_helper_poc.fail_source_file_deletion(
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
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'deletion failure metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_deletion_jobs
       SET status = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after
     WHERE organization_id = p_organization_id
       AND id = p_job_id
       AND status = 'processing'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp();
    RETURN FOUND;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_deletion(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_retention_worker;

COMMENT ON TABLE finance_helper_poc.source_file_deletion_jobs IS
    'Provider-neutral deletion outbox. Completed means the trusted worker supplied a receipt for all object versions; this database does not delete storage bytes.';
COMMENT ON TABLE finance_helper_poc.source_file_legal_holds IS
    'Synthetic POC legal-hold controls. Only a separately authorized compliance routine may place or release holds.';

-- The lifecycle owner is the only role with table access. Worker roles can
-- invoke only their assigned routines; the API application receives no grants.
REVOKE ALL ON finance_helper_poc.source_file_legal_holds,
    finance_helper_poc.source_file_deletion_jobs FROM PUBLIC, finance_helper_app;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_scanner_worker,
    finance_helper_retention_worker, finance_helper_compliance_officer;

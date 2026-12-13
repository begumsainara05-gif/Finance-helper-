-- Bound scanner retries so persistent provider/scanner failures cannot loop forever.
-- Synthetic-data POC only; apply after migration 021.
ALTER TABLE finance_helper_poc.source_file_scan_jobs
    DROP CONSTRAINT source_file_scan_jobs_status_check;

ALTER TABLE finance_helper_poc.source_file_scan_jobs
    ADD CONSTRAINT source_file_scan_jobs_status_check
    CHECK (status IN ('queued', 'processing', 'failed', 'completed', 'dead_letter'));

CREATE OR REPLACE FUNCTION finance_helper_poc.fail_source_file_scan_job(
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
    IF p_organization_id IS NULL OR p_scan_job_id IS NULL OR p_lease_token IS NULL
       OR p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after IS NULL OR p_retry_after < interval '0'
       OR p_retry_after > interval '1 day' THEN
        RAISE EXCEPTION 'scan retry metadata is invalid' USING ERRCODE = '22023';
    END IF;
    PERFORM set_config('app.current_organization_id', p_organization_id::text, true);
    UPDATE finance_helper_poc.source_file_scan_jobs
       SET status = CASE WHEN attempt_count >= 5 THEN 'dead_letter' ELSE 'failed' END,
           failure_code = p_failure_code,
           next_attempt_at = clock_timestamp() + p_retry_after,
           lease_token = NULL,
           lease_expires_at = NULL,
           completed_at = NULL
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
REVOKE ALL ON FUNCTION finance_helper_poc.fail_source_file_scan_job(UUID, UUID, UUID, TEXT, INTERVAL)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_source_file_scan_job(UUID, UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_scanner_worker;

COMMENT ON CONSTRAINT source_file_scan_jobs_status_check
    ON finance_helper_poc.source_file_scan_jobs IS
    'Scanner jobs dead-letter after five claimed attempts; dead-letter jobs are not claimable.';

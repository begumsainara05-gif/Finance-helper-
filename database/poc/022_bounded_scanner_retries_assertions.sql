-- Synthetic proof that scanner retries are bounded and dead-letter is terminal.
BEGIN;

INSERT INTO finance_helper_poc.source_files (
    id, organization_id, client_id, storage_key, content_sha256, byte_size,
    detected_content_type, scan_state, storage_object_version
) VALUES (
    '16000000-0000-4000-8000-000000000005',
    '11000000-0000-4000-8000-000000000001',
    '13000000-0000-4000-8000-000000000001',
    'synthetic-scan-retry-exhaustion', repeat('d', 64), 1024,
    'text/csv', 'quarantined', 'synthetic-scan-retry-version'
);

SET LOCAL ROLE finance_helper_intake_worker;
SELECT finance_helper_poc.enqueue_source_file_scan_jobs(10);
RESET ROLE;

SET LOCAL ROLE finance_helper_scanner_worker;
DO $bounded_retries$
DECLARE
    claimed RECORD;
    attempt INTEGER;
BEGIN
    FOR attempt IN 1..5 LOOP
        SELECT * INTO claimed
          FROM finance_helper_poc.claim_source_file_scan_jobs(1, interval '5 minutes');
        IF claimed.source_file_id <> '16000000-0000-4000-8000-000000000005'
           OR claimed.lease_token IS NULL THEN
            RAISE EXCEPTION 'FAIL: expected scanner job claim for attempt %', attempt;
        END IF;
        IF NOT finance_helper_poc.fail_source_file_scan_job(
            claimed.organization_id, claimed.job_id, claimed.lease_token,
            'synthetic_provider_unavailable', interval '0 seconds'
        ) THEN
            RAISE EXCEPTION 'FAIL: valid lease could not be failed on attempt %', attempt;
        END IF;
    END LOOP;

    SELECT * INTO claimed
      FROM finance_helper_poc.claim_source_file_scan_jobs(1, interval '5 minutes');
    IF claimed.job_id IS NOT NULL THEN
        RAISE EXCEPTION 'FAIL: dead-letter scanner job was claimed again';
    END IF;
END;
$bounded_retries$;
RESET ROLE;

DO $dead_letter_state$
BEGIN
    IF (SELECT status FROM finance_helper_poc.source_file_scan_jobs
         WHERE source_file_id = '16000000-0000-4000-8000-000000000005') <> 'dead_letter' THEN
        RAISE EXCEPTION 'FAIL: scanner job did not dead-letter after five attempts';
    END IF;
END;
$dead_letter_state$;

ROLLBACK;

-- Synthetic proof for the leased scanner queue and result fencing.
BEGIN;

UPDATE finance_helper_poc.source_files
   SET storage_object_version = 'synthetic-scan-queue-version-a',
       retention_expires_at = NULL
 WHERE id = '16000000-0000-4000-8000-000000000001';

SET LOCAL ROLE finance_helper_intake_worker;
SELECT finance_helper_poc.enqueue_source_file_scan_jobs(10);
RESET ROLE;

SET LOCAL ROLE finance_helper_scanner_worker;
DO $scan_worker$
DECLARE
    claimed RECORD;
    attempt_id UUID;
BEGIN
    SELECT * INTO claimed
      FROM finance_helper_poc.claim_source_file_scan_jobs(1, interval '5 minutes');
    IF claimed.source_file_id <> '16000000-0000-4000-8000-000000000001'
       OR claimed.object_version <> 'synthetic-scan-queue-version-a'
       OR claimed.object_sha256 <> repeat('a', 64)
       OR claimed.storage_key IS NULL
       OR claimed.lease_token IS NULL THEN
        RAISE EXCEPTION 'FAIL: scanner claim did not return exact immutable object metadata';
    END IF;

    attempt_id := finance_helper_poc.record_source_file_scan_result(
        claimed.organization_id, claimed.job_id, claimed.lease_token,
        claimed.source_file_id, claimed.object_version, claimed.object_sha256,
        claimed.object_version, claimed.object_sha256,
        'synthetic-test-scanner', '1.0-test', 'synthetic-signature-set',
        clock_timestamp() - interval '1 minute',
        'clean', NULL, clock_timestamp() - interval '10 seconds',
        clock_timestamp() - interval '5 seconds', gen_random_uuid(),
        interval '1 day', interval '10 minutes'
    );
    IF attempt_id IS NULL THEN
        RAISE EXCEPTION 'FAIL: lease-fenced scan result was not recorded';
    END IF;

    BEGIN
        PERFORM count(*) FROM finance_helper_poc.source_files;
        RAISE EXCEPTION 'FAIL: scanner worker directly read source-file metadata';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: scanner worker receives object metadata only through claim routine';
    END;
    BEGIN
        UPDATE finance_helper_poc.source_files
           SET scan_state = 'clean'
         WHERE id = claimed.source_file_id;
        RAISE EXCEPTION 'FAIL: scanner worker directly changed source state';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: scanner worker cannot directly change file state';
    END;
END;
$scan_worker$;
RESET ROLE;

DO $clean$
BEGIN
    IF (SELECT scan_state FROM finance_helper_poc.source_files
         WHERE id = '16000000-0000-4000-8000-000000000001') <> 'clean' THEN
        RAISE EXCEPTION 'FAIL: leased scan did not atomically promote exact file';
    END IF;
    IF (SELECT status FROM finance_helper_poc.source_file_scan_jobs
         WHERE source_file_id = '16000000-0000-4000-8000-000000000001') <> 'completed' THEN
        RAISE EXCEPTION 'FAIL: scan job was not completed with its result';
    END IF;
END;
$clean$;

INSERT INTO finance_helper_poc.source_files (
    id, organization_id, client_id, storage_key, content_sha256, byte_size,
    detected_content_type, scan_state, storage_object_version
) VALUES (
    '16000000-0000-4000-8000-000000000004',
    '11000000-0000-4000-8000-000000000001',
    '13000000-0000-4000-8000-000000000001',
    'synthetic-scan-queue-object-b', repeat('b', 64), 2048,
    'text/csv', 'quarantined', 'synthetic-scan-queue-version-b'
);

SET LOCAL ROLE finance_helper_intake_worker;
SELECT finance_helper_poc.enqueue_source_file_scan_jobs(10);
RESET ROLE;

SET LOCAL ROLE finance_helper_scanner_worker;
DO $failure$
DECLARE
    claimed RECORD;
BEGIN
    SELECT * INTO claimed
      FROM finance_helper_poc.claim_source_file_scan_jobs(1, interval '5 minutes');
    IF claimed.source_file_id <> '16000000-0000-4000-8000-000000000004' THEN
        RAISE EXCEPTION 'FAIL: second synthetic scan job was not claimed';
    END IF;

    BEGIN
        PERFORM finance_helper_poc.record_source_file_scan_result(
            claimed.organization_id, claimed.job_id, claimed.lease_token,
            claimed.source_file_id, claimed.object_version, claimed.object_sha256,
            claimed.object_version, repeat('c', 64),
            'synthetic-test-scanner', '1.0-test', 'synthetic-signature-set',
            clock_timestamp() - interval '1 minute',
            'clean', NULL, clock_timestamp() - interval '10 seconds',
            clock_timestamp() - interval '5 seconds', gen_random_uuid(),
            interval '1 day', interval '10 minutes'
        );
        RAISE EXCEPTION 'FAIL: scanner digest mismatch was accepted';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: mismatched scanner digest is rejected under a valid lease';
    END;

    IF NOT finance_helper_poc.fail_source_file_scan_job(
        claimed.organization_id, claimed.job_id, claimed.lease_token,
        'synthetic_scanner_timeout', interval '5 minutes'
    ) THEN
        RAISE EXCEPTION 'FAIL: scanner failure did not release the lease for retry';
    END IF;
    IF finance_helper_poc.fail_source_file_scan_job(
        claimed.organization_id, claimed.job_id, claimed.lease_token,
        'stale_lease_replay', interval '5 minutes'
    ) THEN
        RAISE EXCEPTION 'FAIL: stale scanner lease was accepted';
    END IF;
END;
$failure$;
RESET ROLE;

DO $retry_state$
BEGIN
    IF (SELECT scan_state FROM finance_helper_poc.source_files
         WHERE id = '16000000-0000-4000-8000-000000000004') <> 'pending_scan' THEN
        RAISE EXCEPTION 'FAIL: scanner failure changed file out of pending scan';
    END IF;
    IF (SELECT status FROM finance_helper_poc.source_file_scan_jobs
         WHERE source_file_id = '16000000-0000-4000-8000-000000000004') <> 'failed' THEN
        RAISE EXCEPTION 'FAIL: scanner failure retry state was not persisted';
    END IF;
END;
$retry_state$;

SET LOCAL ROLE finance_helper_app;
DO $api_denied$
BEGIN
    BEGIN
        PERFORM finance_helper_poc.claim_source_file_scan_jobs(1, interval '5 minutes');
        RAISE EXCEPTION 'FAIL: API role claimed scanner work';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: API role cannot claim scanner work';
    END;
    BEGIN
        PERFORM finance_helper_poc.enqueue_source_file_scan_jobs(1);
        RAISE EXCEPTION 'FAIL: API role enqueued scanner work';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: API role cannot enqueue scanner work';
    END;
END;
$api_denied$;
RESET ROLE;

ROLLBACK;

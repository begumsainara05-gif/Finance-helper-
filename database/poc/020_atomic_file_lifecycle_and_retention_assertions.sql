-- Synthetic integration tests for atomic scan transitions, retention leases,
-- legal holds, and least-privilege worker entry points. Run after migration 020.
BEGIN;

-- Reuse the stable source-file fixture from migration 014 and bind a provider-like
-- immutable version. All object names and content are synthetic.
UPDATE finance_helper_poc.source_files
   SET storage_object_version = 'synthetic-lifecycle-version-a',
       retention_expires_at = NULL
 WHERE id = '16000000-0000-4000-8000-000000000001';

-- Only the scanner worker may call the privileged scan transition. The function
-- locks the authoritative row, writes append-only evidence, and transitions it
-- in one database transaction.
SET LOCAL ROLE finance_helper_scanner_worker;
DO $scan$
DECLARE
    attempt_id UUID;
BEGIN
    attempt_id := finance_helper_poc.record_source_file_scan_result(
        '11000000-0000-4000-8000-000000000001',
        '16000000-0000-4000-8000-000000000001',
        'synthetic-lifecycle-version-a', repeat('a', 64),
        'synthetic-lifecycle-version-a', repeat('a', 64),
        'synthetic-test-scanner', '1.0-test', 'synthetic-signature-set',
        clock_timestamp() - interval '1 minute',
        'clean', NULL,
        clock_timestamp() - interval '10 seconds',
        clock_timestamp() - interval '5 seconds',
        gen_random_uuid(), interval '1 day', interval '10 minutes'
    );
    IF attempt_id IS NULL THEN
        RAISE EXCEPTION 'FAIL: scan attempt ID was not returned';
    END IF;

    BEGIN
        PERFORM finance_helper_poc.record_source_file_scan_result(
            '11000000-0000-4000-8000-000000000001',
            '16000000-0000-4000-8000-000000000001',
            'synthetic-lifecycle-version-a', repeat('a', 64),
            'synthetic-lifecycle-version-a', repeat('b', 64),
            'synthetic-test-scanner', '1.0-test', 'synthetic-signature-set',
            clock_timestamp() - interval '1 minute',
            'clean', NULL,
            clock_timestamp() - interval '10 seconds',
            clock_timestamp() - interval '5 seconds',
            gen_random_uuid(), interval '1 day', interval '10 minutes'
        );
        RAISE EXCEPTION 'FAIL: mismatched scanner digest was accepted';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: mismatched scan digest is rejected';
    END;

    BEGIN
        UPDATE finance_helper_poc.source_files
           SET scan_state = 'clean'
         WHERE id = '16000000-0000-4000-8000-000000000001';
        RAISE EXCEPTION 'FAIL: scanner worker updated source state directly';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: scanner worker cannot update source state directly';
    END;
END;
$scan$;
RESET ROLE;

DO $scan_state$
BEGIN
    IF (SELECT scan_state FROM finance_helper_poc.source_files
         WHERE id = '16000000-0000-4000-8000-000000000001') <> 'clean' THEN
        RAISE EXCEPTION 'FAIL: atomic clean transition did not occur';
    END IF;
    IF (SELECT count(*) FROM finance_helper_poc.source_file_scan_attempts
         WHERE source_file_id = '16000000-0000-4000-8000-000000000001'
           AND verdict = 'clean'
           AND signature_database_updated_at IS NOT NULL) <> 1 THEN
        RAISE EXCEPTION 'FAIL: immutable evidence was not recorded with signature freshness';
    END IF;
END;
$scan_state$;

-- Two expired synthetic files: one held and one eligible for deletion.
INSERT INTO finance_helper_poc.source_files (
    id, organization_id, client_id, storage_key, content_sha256, byte_size,
    detected_content_type, scan_state, retention_expires_at, storage_object_version
) VALUES
(
    '16000000-0000-4000-8000-000000000002',
    '11000000-0000-4000-8000-000000000001',
    '13000000-0000-4000-8000-000000000001',
    'synthetic-lifecycle-object-b', repeat('b', 64), 1024,
    'text/csv', 'quarantined', clock_timestamp() - interval '2 days',
    'synthetic-lifecycle-version-b'
),
(
    '16000000-0000-4000-8000-000000000003',
    '11000000-0000-4000-8000-000000000001',
    '13000000-0000-4000-8000-000000000001',
    'synthetic-lifecycle-object-c', repeat('c', 64), 2048,
    'text/csv', 'quarantined', clock_timestamp() - interval '2 days',
    'synthetic-lifecycle-version-c'
);

SET LOCAL ROLE finance_helper_compliance_officer;
SELECT finance_helper_poc.place_source_file_legal_hold(
    '11000000-0000-4000-8000-000000000001',
    '16000000-0000-4000-8000-000000000002',
    repeat('e', 64)
);
RESET ROLE;

SET LOCAL ROLE finance_helper_retention_worker;
DO $retention$
DECLARE
    inserted_count INTEGER;
    claimed RECORD;
    claimed_held RECORD;
BEGIN
    inserted_count := finance_helper_poc.enqueue_expired_source_file_deletions(
        clock_timestamp(), 100
    );
    IF inserted_count <> 2 THEN
        RAISE EXCEPTION 'FAIL: expected two deletion jobs, got %', inserted_count;
    END IF;

    SELECT * INTO claimed
      FROM finance_helper_poc.claim_source_file_deletion_jobs(10, interval '5 minutes');
    IF claimed.source_file_id <> '16000000-0000-4000-8000-000000000003' THEN
        RAISE EXCEPTION 'FAIL: worker claimed a legal-held file or skipped eligible file';
    END IF;

    BEGIN
        PERFORM finance_helper_poc.complete_source_file_deletion(
            claimed.organization_id, claimed.job_id, claimed.lease_token,
            claimed.object_version, false, 2, repeat('d', 64)
        );
        RAISE EXCEPTION 'FAIL: incomplete provider deletion receipt was accepted';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: deletion requires all object versions and a provider receipt';
    END;

    IF NOT finance_helper_poc.complete_source_file_deletion(
        claimed.organization_id, claimed.job_id, claimed.lease_token,
        claimed.object_version, true, 2, repeat('d', 64)
    ) THEN
        RAISE EXCEPTION 'FAIL: valid deletion receipt was not accepted';
    END IF;

    SELECT * INTO claimed_held
      FROM finance_helper_poc.claim_source_file_deletion_jobs(10, interval '5 minutes');
    IF claimed_held.job_id IS NOT NULL THEN
        RAISE EXCEPTION 'FAIL: worker claimed a legal-held file';
    END IF;

    IF NOT finance_helper_poc.fail_source_file_deletion(
        claimed.organization_id, claimed.job_id, claimed.lease_token,
        'duplicate_completion', interval '5 minutes'
    ) IS FALSE THEN
        RAISE EXCEPTION 'FAIL: stale lease was accepted after completion';
    END IF;
END;
$retention$;
RESET ROLE;

DO $deletion_state$
BEGIN
    IF (SELECT scan_state FROM finance_helper_poc.source_files
         WHERE id = '16000000-0000-4000-8000-000000000003') <> 'deleted' THEN
        RAISE EXCEPTION 'FAIL: provider-confirmed object deletion did not tombstone source file';
    END IF;
    IF (SELECT status FROM finance_helper_poc.source_file_deletion_jobs
         WHERE source_file_id = '16000000-0000-4000-8000-000000000003') <> 'completed' THEN
        RAISE EXCEPTION 'FAIL: deletion job was not completed';
    END IF;
    IF (SELECT status FROM finance_helper_poc.source_file_deletion_jobs
         WHERE source_file_id = '16000000-0000-4000-8000-000000000002') <> 'blocked_legal_hold' THEN
        RAISE EXCEPTION 'FAIL: legal hold did not block deletion';
    END IF;
END;
$deletion_state$;

-- Releasing the hold re-queues the blocked job; it does not falsely complete it.
SET LOCAL ROLE finance_helper_compliance_officer;
DO $release$
DECLARE hold_id UUID;
BEGIN
    SELECT id INTO hold_id
      FROM finance_helper_poc.source_file_legal_holds
     WHERE source_file_id = '16000000-0000-4000-8000-000000000002'
       AND status = 'active';
    IF NOT finance_helper_poc.release_source_file_legal_hold(
        '11000000-0000-4000-8000-000000000001', hold_id
    ) THEN
        RAISE EXCEPTION 'FAIL: legal hold release did not succeed';
    END IF;
END;
$release$;
RESET ROLE;

SET LOCAL ROLE finance_helper_retention_worker;
DO $retry$
DECLARE claimed RECORD;
BEGIN
    PERFORM finance_helper_poc.enqueue_expired_source_file_deletions(clock_timestamp(), 100);
    SELECT * INTO claimed
      FROM finance_helper_poc.claim_source_file_deletion_jobs(10, interval '5 minutes');
    IF claimed.source_file_id <> '16000000-0000-4000-8000-000000000002' THEN
        RAISE EXCEPTION 'FAIL: released legal hold did not re-queue the file';
    END IF;
    IF NOT finance_helper_poc.fail_source_file_deletion(
        claimed.organization_id, claimed.job_id, claimed.lease_token,
        'synthetic_provider_timeout', interval '5 minutes'
    ) THEN
        RAISE EXCEPTION 'FAIL: valid deletion failure was not recorded';
    END IF;
END;
$retry$;
RESET ROLE;

DO $least_privilege$
BEGIN
    IF (SELECT status FROM finance_helper_poc.source_file_deletion_jobs
         WHERE source_file_id = '16000000-0000-4000-8000-000000000002') <> 'failed' THEN
        RAISE EXCEPTION 'FAIL: deletion retry state was not persisted';
    END IF;
END;
$least_privilege$;

SET LOCAL ROLE finance_helper_app;
DO $app_denied$
BEGIN
    BEGIN
        PERFORM finance_helper_poc.record_source_file_scan_result(
            '11000000-0000-4000-8000-000000000001',
            '16000000-0000-4000-8000-000000000001',
            'synthetic-lifecycle-version-a', repeat('a', 64),
            'synthetic-lifecycle-version-a', repeat('a', 64),
            'forged-app-scanner', '0', 'synthetic-forged-signatures',
            clock_timestamp(), 'clean', NULL, clock_timestamp(), clock_timestamp(),
            gen_random_uuid(), interval '1 day', interval '10 minutes'
        );
        RAISE EXCEPTION 'FAIL: API role invoked privileged scan transition';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: API role cannot invoke scanner lifecycle routine';
    END;
    BEGIN
        PERFORM count(*) FROM finance_helper_poc.source_file_deletion_jobs;
        RAISE EXCEPTION 'FAIL: API role read retention queue';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: API role cannot read retention queue';
    END;
END;
$app_denied$;
RESET ROLE;

ROLLBACK;

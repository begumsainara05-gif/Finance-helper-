-- Exercise clean-only queueing, exact lease fencing, atomic import persistence and retries.
-- Synthetic fixtures only; all rows are rolled back.
BEGIN;

INSERT INTO finance_helper_poc.source_files (
    id, organization_id, client_id, storage_key, content_sha256,
    byte_size, detected_content_type, scan_state, storage_object_version,
    source_type, idempotency_key, request_sha256, uploaded_by_user_id, created_at
) VALUES
(
    '16000000-0000-4000-8000-000000000025',
    '11000000-0000-4000-8000-000000000001',
    '13000000-0000-4000-8000-000000000001',
    'quarantine/16000000-0000-4000-8000-000000000025/synthetic-version-a',
    repeat('a', 64), 128, 'application/octet-stream', 'quarantined',
    'synthetic-version-a', 'gstr2b', 'parser-fixture-a', repeat('b', 64),
    '12000000-0000-4000-8000-000000000006', now() - interval '3 minutes'
),
(
    '16000000-0000-4000-8000-000000000026',
    '11000000-0000-4000-8000-000000000001',
    '13000000-0000-4000-8000-000000000001',
    'quarantine/16000000-0000-4000-8000-000000000026/synthetic-version-b',
    repeat('c', 64), 128, 'application/octet-stream', 'quarantined',
    'synthetic-version-b', 'purchase_register', 'parser-fixture-b', repeat('d', 64),
    '12000000-0000-4000-8000-000000000006', now() - interval '2 minutes'
),
(
    '16000000-0000-4000-8000-000000000027',
    '11000000-0000-4000-8000-000000000001',
    '13000000-0000-4000-8000-000000000001',
    'quarantine/16000000-0000-4000-8000-000000000027/synthetic-version-c',
    repeat('e', 64), 128, 'application/octet-stream', 'quarantined',
    'synthetic-version-c', 'gstr2b', 'parser-fixture-c', repeat('f', 64),
    '12000000-0000-4000-8000-000000000006', now() - interval '1 minute'
),
(
    '16000000-0000-4000-8000-000000000029',
    '11000000-0000-4000-8000-000000000001',
    '13000000-0000-4000-8000-000000000001',
    'quarantine/16000000-0000-4000-8000-000000000029/synthetic-version-d',
    repeat('7', 64), 128, 'application/octet-stream', 'quarantined',
    'synthetic-version-d', 'purchase_register', 'parser-fixture-d', repeat('8', 64),
    '12000000-0000-4000-8000-000000000006', now()
);

SET LOCAL ROLE finance_helper_file_lifecycle_owner;
UPDATE finance_helper_poc.source_files
   SET scan_state = 'clean'
 WHERE id IN (
    '16000000-0000-4000-8000-000000000025',
    '16000000-0000-4000-8000-000000000027',
    '16000000-0000-4000-8000-000000000029'
 );
RESET ROLE;

SET LOCAL ROLE finance_helper_parser_worker;
DO $$
DECLARE
    enqueued INTEGER;
    claimed RECORD;
    retry_claim RECORD;
    import_id UUID;
    attempt INTEGER;
    fail_result BOOLEAN;
    error_payload JSONB;
BEGIN
    SELECT finance_helper_poc.enqueue_clean_source_file_import_jobs(100)
      INTO enqueued;
    IF enqueued <> 3 THEN
        RAISE EXCEPTION 'parser queue should enqueue exactly three clean files, got %', enqueued;
    END IF;

    SELECT * INTO claimed
      FROM finance_helper_poc.claim_source_file_import_jobs(1, interval '10 minutes');
    IF claimed.job_id IS NULL OR claimed.source_file_id IS NULL
       OR claimed.object_version <> 'synthetic-version-a' THEN
        RAISE EXCEPTION 'parser claim did not return the expected exact clean object';
    END IF;

    -- The privileged completion routine must reject oversized diagnostics.
    BEGIN
        PERFORM finance_helper_poc.complete_source_file_import_job(
            claimed.organization_id, claimed.job_id, claimed.lease_token,
            claimed.source_file_id, claimed.object_version, claimed.object_sha256,
            'test-parser-v1', '[]'::jsonb,
            jsonb_build_array(jsonb_build_object('row', 2, 'message', repeat('x', 301)))
        );
        RAISE EXCEPTION 'oversized parser validation message was accepted';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;

    -- Invalid row shape must fail before any import record is committed.
    BEGIN
        PERFORM finance_helper_poc.complete_source_file_import_job(
            claimed.organization_id, claimed.job_id, claimed.lease_token,
            claimed.source_file_id, claimed.object_version, claimed.object_sha256,
            'test-parser-v1', '[{"source_row":2}]'::jsonb, '[]'::jsonb
        );
        RAISE EXCEPTION 'invalid parser row shape was accepted';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;

    SELECT finance_helper_poc.complete_source_file_import_job(
        claimed.organization_id, claimed.job_id, claimed.lease_token,
        claimed.source_file_id, claimed.object_version, claimed.object_sha256,
        'test-parser-v1',
        '[{"supplier_gstin":"SYNTHETIC1","recipient_gstin":"SYNTHETIC2","document_type":"invoice","invoice_number":"SYNTHETIC-001","invoice_date":"2026-12-01","taxable_value":"100.00","igst":"18.00","cgst":"0.00","sgst":"0.00","cess":"0.00","source_row":2}]'::jsonb,
        '[]'::jsonb
    ) INTO import_id;
    IF import_id IS NULL THEN
        RAISE EXCEPTION 'clean parser result did not create an import job';
    END IF;

    SELECT * INTO retry_claim
      FROM finance_helper_poc.claim_source_file_import_jobs(1, interval '10 minutes');
    IF retry_claim.job_id IS NULL
       OR retry_claim.source_file_id <> '16000000-0000-4000-8000-000000000027'::uuid THEN
        RAISE EXCEPTION 'second clean file was not independently claimable';
    END IF;

    BEGIN
        PERFORM finance_helper_poc.complete_source_file_import_job(
            retry_claim.organization_id, retry_claim.job_id,
            'ffffffff-ffff-4fff-8fff-ffffffffffff'::uuid,
            retry_claim.source_file_id, retry_claim.object_version,
            retry_claim.object_sha256, 'test-parser-v1', '[]'::jsonb, '[]'::jsonb
        );
        RAISE EXCEPTION 'stale parser lease token was accepted';
    EXCEPTION WHEN SQLSTATE '23514' THEN
        NULL;
    END;

    FOR attempt IN 1..5 LOOP
        IF attempt > 1 THEN
            SELECT * INTO retry_claim
              FROM finance_helper_poc.claim_source_file_import_jobs(1, interval '10 minutes');
            IF retry_claim.job_id IS NULL THEN
                RAISE EXCEPTION 'parser retry % could not claim failed job', attempt;
            END IF;
        END IF;
        SELECT finance_helper_poc.fail_source_file_import_job(
            retry_claim.organization_id, retry_claim.job_id,
            retry_claim.lease_token, 'synthetic_retry_failure', interval '0'
        ) INTO fail_result;
        IF fail_result IS DISTINCT FROM true THEN
            RAISE EXCEPTION 'parser retry % did not release its active lease', attempt;
        END IF;
    END LOOP;

    -- A clean file with no valid rows is still recorded as a failed import.
    -- Its validation summary must retain only the first 50 bounded messages.
    SELECT * INTO retry_claim
      FROM finance_helper_poc.claim_source_file_import_jobs(1, interval '10 minutes');
    IF retry_claim.job_id IS NULL
       OR retry_claim.source_file_id <> '16000000-0000-4000-8000-000000000029'::uuid THEN
        RAISE EXCEPTION 'all-invalid clean file was not independently claimable';
    END IF;
    SELECT jsonb_agg(
        jsonb_build_object('row', n, 'message', repeat('x', 300))
        ORDER BY n
    ) INTO error_payload
      FROM generate_series(1, 51) AS n;
    SELECT finance_helper_poc.complete_source_file_import_job(
        retry_claim.organization_id, retry_claim.job_id, retry_claim.lease_token,
        retry_claim.source_file_id, retry_claim.object_version, retry_claim.object_sha256,
        'test-parser-v1', '[]'::jsonb, error_payload
    ) INTO import_id;
    IF import_id IS NULL THEN
        RAISE EXCEPTION 'all-invalid clean file did not persist its failed import history';
    END IF;
END;
$$;
RESET ROLE;

DO $$
DECLARE
    import_id UUID;
    record_count INTEGER;
    audit_count INTEGER;
    completed_count INTEGER;
    dead_letter_count INTEGER;
    quarantined_queue_count INTEGER;
BEGIN
    SELECT id INTO import_id
      FROM finance_helper_poc.import_jobs
     WHERE source_file_id = '16000000-0000-4000-8000-000000000025';
    IF import_id IS NULL THEN
        RAISE EXCEPTION 'completed clean file has no import history';
    END IF;
    SELECT count(*) INTO record_count
      FROM finance_helper_poc.source_records
     WHERE import_job_id = import_id;
    IF record_count <> 1 THEN
        RAISE EXCEPTION 'normalized source record was not committed atomically';
    END IF;
    SELECT count(*) INTO audit_count
      FROM finance_helper_poc.audit_events
     WHERE event_type = 'source_file.import_processed'
       AND entity_id = import_id::text
       AND actor_user_id = '12000000-0000-4000-8000-000000000006';
    IF audit_count <> 1 THEN
        RAISE EXCEPTION 'uploader-attributed import audit event is missing';
    END IF;
    SELECT count(*) INTO completed_count
      FROM finance_helper_poc.source_file_import_jobs
     WHERE source_file_id = '16000000-0000-4000-8000-000000000025'
       AND status = 'completed';
    IF completed_count <> 1 THEN
        RAISE EXCEPTION 'successful parser queue job was not completed';
    END IF;
    SELECT count(*) INTO dead_letter_count
      FROM finance_helper_poc.source_file_import_jobs
     WHERE source_file_id = '16000000-0000-4000-8000-000000000027'
       AND status = 'dead_letter' AND attempt_count = 5;
    IF dead_letter_count <> 1 THEN
        RAISE EXCEPTION 'parser retry exhaustion did not dead-letter after five attempts';
    END IF;
    SELECT count(*) INTO quarantined_queue_count
      FROM finance_helper_poc.source_file_import_jobs
     WHERE source_file_id = '16000000-0000-4000-8000-000000000026';
    IF quarantined_queue_count <> 0 THEN
        RAISE EXCEPTION 'unscanned quarantined file was enqueued for parsing';
    END IF;

    SELECT count(*) INTO completed_count
      FROM finance_helper_poc.import_jobs
     WHERE source_file_id = '16000000-0000-4000-8000-000000000029'
       AND status = 'failed' AND failure_code = 'no_valid_records'
       AND valid_record_count = 0 AND invalid_record_count = 51;
    IF completed_count <> 1 THEN
        RAISE EXCEPTION 'all-invalid clean file did not persist a failed import summary';
    END IF;
    IF (SELECT jsonb_array_length(validation_summary->'errors')
          FROM finance_helper_poc.import_jobs
         WHERE source_file_id = '16000000-0000-4000-8000-000000000029') <> 50
       OR (SELECT validation_summary->>'errors_truncated'
             FROM finance_helper_poc.import_jobs
            WHERE source_file_id = '16000000-0000-4000-8000-000000000029') <> 'true' THEN
        RAISE EXCEPTION 'failed import validation summary was not bounded to 50 errors';
    END IF;
    IF EXISTS (
        SELECT 1 FROM finance_helper_poc.source_records r
        JOIN finance_helper_poc.import_jobs i ON i.id = r.import_job_id
        WHERE i.source_file_id = '16000000-0000-4000-8000-000000000029'
    ) THEN
        RAISE EXCEPTION 'all-invalid import unexpectedly persisted source records';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM finance_helper_poc.audit_events a
        JOIN finance_helper_poc.import_jobs i ON i.id::text = a.entity_id
        WHERE i.source_file_id = '16000000-0000-4000-8000-000000000029'
          AND a.event_type = 'source_file.import_processed'
          AND a.actor_user_id = '12000000-0000-4000-8000-000000000006'
    ) THEN
        RAISE EXCEPTION 'all-invalid import did not produce uploader-attributed audit evidence';
    END IF;
END;
$$;

-- Application cannot spoof the recorded uploader identity.
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000004', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.source_files (
            id, organization_id, client_id, uploaded_by_user_id, storage_key,
            content_sha256, byte_size, detected_content_type
        ) VALUES (
            '16000000-0000-4000-8000-000000000028',
            '11000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '12000000-0000-4000-8000-000000000006',
            'quarantine/16000000-0000-4000-8000-000000000028/spoofed-uploader',
            repeat('9', 64), 128, 'application/octet-stream'
        );
        RAISE EXCEPTION 'application role spoofed the source-file uploader';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END;
$$;
RESET ROLE;

ROLLBACK;

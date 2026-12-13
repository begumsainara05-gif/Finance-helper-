-- Synthetic proof of exact-object scan evidence constraints, append-only behavior,
-- and denial of all evidence access to the normal application role.
-- Run after 019_immutable_file_scan_evidence.sql and 014 fixture assertions.

BEGIN;

-- 014 creates this quarantined synthetic file. Simulate the immutable
-- version returned by an intake provider before recording any scan attempt.
UPDATE finance_helper_poc.source_files
SET storage_object_version = 'synthetic-version-1'
WHERE id = '16000000-0000-4000-8000-000000000001';

-- Evidence must not be accepted while intake has no immutable version.
UPDATE finance_helper_poc.source_files
SET storage_object_version = NULL
WHERE id = '16000000-0000-4000-8000-000000000001';
DO $assert$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.source_file_scan_attempts (
            organization_id, client_id, source_file_id, attempt_number,
            object_version, object_sha256, scanned_object_version, scanned_sha256,
            scanner_product, scanner_version, signature_database_version,
            verdict, started_at, completed_at, correlation_id
        ) VALUES (
            '11000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '16000000-0000-4000-8000-000000000001',
            1, 'synthetic-version-1', repeat('a', 64),
            'synthetic-version-1', repeat('a', 64),
            'synthetic-test-scanner', '1.0-test', 'synthetic-signatures-1',
            'clean', now(), now(), gen_random_uuid()
        );
        RAISE EXCEPTION 'FAIL: scan evidence accepted without intake object version';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: scan evidence requires an authoritative intake object version';
    END;
END $assert$;
UPDATE finance_helper_poc.source_files
SET storage_object_version = 'synthetic-version-1'
WHERE id = '16000000-0000-4000-8000-000000000001';

-- A valid clean attempt must bind the scanner's result to the exact stored
-- immutable version and digest.
INSERT INTO finance_helper_poc.source_file_scan_attempts (
    organization_id, client_id, source_file_id, attempt_number,
    object_version, object_sha256, scanned_object_version, scanned_sha256,
    scanner_product, scanner_version, signature_database_version,
    verdict, failure_code, started_at, completed_at, correlation_id
) VALUES (
    '11000000-0000-4000-8000-000000000001',
    '13000000-0000-4000-8000-000000000001',
    '16000000-0000-4000-8000-000000000001',
    1, 'synthetic-version-1', repeat('a', 64),
    'synthetic-version-1', repeat('a', 64),
    'synthetic-test-scanner', '1.0-test', 'synthetic-signatures-1',
    'clean', NULL, now() - interval '2 seconds', now(), gen_random_uuid()
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM finance_helper_poc.source_file_scan_attempts
        WHERE source_file_id = '16000000-0000-4000-8000-000000000001'
          AND attempt_number = 1
          AND verdict = 'clean'
    ) THEN
        RAISE EXCEPTION 'FAIL: exact-version synthetic clean evidence was not recorded';
    END IF;

    BEGIN
        INSERT INTO finance_helper_poc.source_file_scan_attempts (
            organization_id, client_id, source_file_id, attempt_number,
            object_version, object_sha256, scanned_object_version, scanned_sha256,
            scanner_product, scanner_version, signature_database_version,
            verdict, failure_code, started_at, completed_at, correlation_id
        ) VALUES (
            '11000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '16000000-0000-4000-8000-000000000001',
            2, 'forged-intake-version', repeat('a', 64),
            'forged-intake-version', repeat('a', 64),
            'synthetic-test-scanner', '1.0-test', 'synthetic-signatures-1',
            'clean', NULL, now() - interval '2 seconds', now(), gen_random_uuid()
        );
        RAISE EXCEPTION 'FAIL: scan evidence detached from authoritative source-file version';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: scan evidence must match authoritative source-file version and digest';
    END;

    BEGIN
        INSERT INTO finance_helper_poc.source_file_scan_attempts (
            organization_id, client_id, source_file_id, attempt_number,
            object_version, object_sha256, scanned_object_version, scanned_sha256,
            scanner_product, scanner_version, signature_database_version,
            verdict, failure_code, started_at, completed_at, correlation_id
        ) VALUES (
            '11000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '16000000-0000-4000-8000-000000000001',
            2, 'synthetic-version-1', repeat('b', 64),
            'synthetic-version-1', repeat('b', 64),
            'synthetic-test-scanner', '1.0-test', 'synthetic-signatures-1',
            'clean', NULL, now() - interval '2 seconds', now(), gen_random_uuid()
        );
        RAISE EXCEPTION 'FAIL: scan evidence detached from authoritative source-file digest';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: scan evidence must match authoritative source-file digest';
    END;

    BEGIN
        INSERT INTO finance_helper_poc.source_file_scan_attempts (
            organization_id, client_id, source_file_id, attempt_number,
            object_version, object_sha256, scanned_object_version, scanned_sha256,
            scanner_product, scanner_version, signature_database_version,
            verdict, failure_code, started_at, completed_at, correlation_id
        ) VALUES (
            '11000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '16000000-0000-4000-8000-000000000001',
            2, 'synthetic-version-1', repeat('a', 64),
            'different-version', repeat('b', 64),
            'synthetic-test-scanner', '1.0-test', 'synthetic-signatures-1',
            'clean', NULL, now() - interval '2 seconds', now(), gen_random_uuid()
        );
        RAISE EXCEPTION 'FAIL: mismatched object version/digest accepted a clean verdict';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: clean verdict requires exact object version and digest';
    END;

    BEGIN
        INSERT INTO finance_helper_poc.source_file_scan_attempts (
            organization_id, client_id, source_file_id, attempt_number,
            object_version, object_sha256, scanned_object_version, scanned_sha256,
            scanner_product, scanner_version, signature_database_version,
            verdict, failure_code, started_at, completed_at, correlation_id
        ) VALUES (
            '11000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '16000000-0000-4000-8000-000000000001',
            2, 'synthetic-version-1', repeat('a', 64),
            'synthetic-version-1', repeat('a', 64),
            'synthetic-test-scanner', '1.0-test', 'synthetic-signatures-1',
            'rejected', NULL, now() - interval '2 seconds', now(), gen_random_uuid()
        );
        RAISE EXCEPTION 'FAIL: rejected verdict without a failure code was accepted';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS: rejected verdict requires a bounded failure code';
    END;
END $$;

-- Verify the trigger rejects both forms of evidence tampering/deletion.
DO $$
BEGIN
    BEGIN
        UPDATE finance_helper_poc.source_file_scan_attempts
        SET verdict = 'rejected'
        WHERE source_file_id = '16000000-0000-4000-8000-000000000001'
          AND attempt_number = 1;
        RAISE EXCEPTION 'FAIL: scan evidence update was accepted';
    EXCEPTION WHEN SQLSTATE '55000' THEN
        RAISE NOTICE 'PASS: scan evidence updates are rejected';
    END;

    BEGIN
        DELETE FROM finance_helper_poc.source_file_scan_attempts
        WHERE source_file_id = '16000000-0000-4000-8000-000000000001'
          AND attempt_number = 1;
        RAISE EXCEPTION 'FAIL: scan evidence delete was accepted';
    EXCEPTION WHEN SQLSTATE '55000' THEN
        RAISE NOTICE 'PASS: scan evidence deletes are rejected';
    END;
END $$;

-- Once evidence exists, authoritative object identity cannot be rewritten.
DO $assert$
BEGIN
    BEGIN
        UPDATE finance_helper_poc.source_files
        SET storage_object_version = 'replacement-version'
        WHERE id = '16000000-0000-4000-8000-000000000001';
        RAISE EXCEPTION 'FAIL: source-file object identity changed after scan evidence';
    EXCEPTION WHEN SQLSTATE '55000' THEN
        RAISE NOTICE 'PASS: source-file object identity is immutable after scan evidence';
    END;
END $assert$;

-- Normal app role must not even read or insert scanner evidence.
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000006', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $$
BEGIN
    BEGIN
        PERFORM count(*) FROM finance_helper_poc.source_file_scan_attempts;
        RAISE EXCEPTION 'FAIL: application role read scanner evidence';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: application role cannot read scanner evidence';
    END;

    BEGIN
        INSERT INTO finance_helper_poc.source_file_scan_attempts (
            organization_id, client_id, source_file_id, attempt_number,
            object_version, object_sha256, scanned_object_version, scanned_sha256,
            scanner_product, scanner_version, signature_database_version,
            verdict, started_at, completed_at, correlation_id
        ) VALUES (
            '11000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '16000000-0000-4000-8000-000000000001',
            3, 'forged-version', repeat('a', 64),
            'forged-version', repeat('a', 64),
            'forged-client-scanner', '0', 'forged-signatures',
            'clean', now(), now(), gen_random_uuid()
        );
        RAISE EXCEPTION 'FAIL: application role forged scanner evidence';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: application role cannot insert scanner evidence';
    END;
END $$;

ROLLBACK;

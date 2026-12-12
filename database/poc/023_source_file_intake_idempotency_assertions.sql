-- Synthetic assertions for organization-scoped file-intake idempotency.
BEGIN;

SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000004', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);

INSERT INTO finance_helper_poc.source_files (
    id, organization_id, client_id, storage_key, content_sha256, byte_size,
    detected_content_type, scan_state, storage_object_version,
    source_type, idempotency_key, request_sha256
) VALUES (
    '16000000-0000-4000-8000-000000000006',
    '11000000-0000-4000-8000-000000000001',
    '13000000-0000-4000-8000-000000000001',
    'quarantine/16000000-0000-4000-8000-000000000006/0123456789abcdef0123456789abcdef',
    repeat('e', 64), 128, 'application/octet-stream', 'quarantined',
    'synthetic-intake-version', 'gstr2b', 'synthetic-intake-key-001', repeat('f', 64)
);

DO $same_key_conflict$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.source_files (
            id, organization_id, client_id, storage_key, content_sha256, byte_size,
            detected_content_type, scan_state, storage_object_version,
            source_type, idempotency_key, request_sha256
        ) VALUES (
            '16000000-0000-4000-8000-000000000007',
            '11000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            'quarantine/16000000-0000-4000-8000-000000000007/1123456789abcdef0123456789abcdef',
            repeat('d', 64), 128, 'application/octet-stream', 'quarantined',
            'synthetic-intake-version-2', 'gstr2b', 'synthetic-intake-key-001', repeat('d', 64)
        );
        RAISE EXCEPTION 'FAIL: duplicate organization intake key was accepted';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'PASS: duplicate organization intake key is rejected';
    END;
END;
$same_key_conflict$;

RESET ROLE;

BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000003', true);
SELECT set_config('app.current_organization_id', '11000000-0000-4000-8000-000000000001', true);
DO $reviewer_denied$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.source_files (
            organization_id, client_id, storage_key, content_sha256, byte_size,
            detected_content_type, scan_state, storage_object_version,
            source_type, idempotency_key, request_sha256
        ) VALUES (
            '11000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            'quarantine/reviewer-denied-object-00000000000000000000000000000000',
            repeat('c', 64), 128, 'application/octet-stream', 'quarantined',
            'synthetic-reviewer-version', 'gstr2b', 'reviewer-forbidden-key', repeat('c', 64)
        );
        RAISE EXCEPTION 'FAIL: reviewer created a quarantined source file';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: reviewer cannot create a quarantined source file';
    END;
END;
$reviewer_denied$;
ROLLBACK;

ROLLBACK;

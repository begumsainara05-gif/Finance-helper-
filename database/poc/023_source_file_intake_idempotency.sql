-- Add idempotent intake metadata for the provider-backed quarantine endpoint.
-- Synthetic-data POC only; apply after migration 022.
ALTER TABLE finance_helper_poc.source_files
    ADD COLUMN source_type TEXT
        CHECK (source_type IS NULL OR source_type IN ('gstr2b', 'purchase_register')),
    ADD COLUMN idempotency_key TEXT
        CHECK (idempotency_key IS NULL OR length(idempotency_key) BETWEEN 1 AND 160),
    ADD COLUMN request_sha256 TEXT
        CHECK (request_sha256 IS NULL OR request_sha256 ~ '^[0-9a-f]{64}$'),
    ADD CONSTRAINT source_files_intake_idempotency_pair_check
        CHECK (
            (idempotency_key IS NULL AND request_sha256 IS NULL)
            OR (idempotency_key IS NOT NULL AND request_sha256 IS NOT NULL AND source_type IS NOT NULL)
        );

CREATE UNIQUE INDEX source_files_org_idempotency_key_idx
    ON finance_helper_poc.source_files (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

COMMENT ON COLUMN finance_helper_poc.source_files.idempotency_key IS
    'Organization-scoped intake idempotency key; original bytes remain in private quarantine storage.';
COMMENT ON COLUMN finance_helper_poc.source_files.request_sha256 IS
    'Server-derived request fingerprint binding client, source type, size and exact file digest.';

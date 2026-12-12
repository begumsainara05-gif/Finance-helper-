-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY. Never apply to production.
-- Reserves an immutable evidence ledger for future provider-backed scanning.
-- No application or worker role is authorized to write scan verdicts in this POC.

CREATE TABLE finance_helper_poc.source_file_scan_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    source_file_id UUID NOT NULL,
    attempt_number INTEGER NOT NULL CHECK (attempt_number > 0),
    object_version TEXT NOT NULL
        CHECK (length(object_version) BETWEEN 1 AND 512),
    object_sha256 TEXT NOT NULL
        CHECK (object_sha256 ~ '^[0-9a-f]{64}$'),
    scanned_object_version TEXT NOT NULL
        CHECK (length(scanned_object_version) BETWEEN 1 AND 512),
    scanned_sha256 TEXT NOT NULL
        CHECK (scanned_sha256 ~ '^[0-9a-f]{64}$'),
    scanner_product TEXT NOT NULL
        CHECK (length(trim(scanner_product)) BETWEEN 1 AND 120),
    scanner_version TEXT NOT NULL
        CHECK (length(trim(scanner_version)) BETWEEN 1 AND 80),
    signature_database_version TEXT NOT NULL
        CHECK (length(trim(signature_database_version)) BETWEEN 1 AND 120),
    verdict TEXT NOT NULL CHECK (verdict IN ('clean', 'rejected', 'error')),
    failure_code TEXT
        CHECK (failure_code IS NULL OR failure_code ~ '^[a-z0-9_]{1,64}$'),
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL,
    correlation_id UUID NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, source_file_id, attempt_number),
    FOREIGN KEY (organization_id, client_id, source_file_id)
        REFERENCES finance_helper_poc.source_files (organization_id, client_id, id),
    CHECK (completed_at >= started_at),
    CHECK (
        (verdict = 'clean'
            AND object_version = scanned_object_version
            AND object_sha256 = scanned_sha256
            AND failure_code IS NULL)
        OR
        (verdict = 'rejected' AND failure_code IS NOT NULL)
        OR
        (verdict = 'error' AND failure_code IS NOT NULL)
    )
);

COMMENT ON TABLE finance_helper_poc.source_file_scan_attempts IS
    'POC evidence ledger only. No app/worker role can write or read it; records do not authorize clean state transitions.';

CREATE INDEX source_file_scan_attempts_org_file_idx
    ON finance_helper_poc.source_file_scan_attempts
       (organization_id, source_file_id, attempt_number DESC);

ALTER TABLE finance_helper_poc.source_file_scan_attempts
    ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_helper_poc.source_file_scan_attempts
    FORCE ROW LEVEL SECURITY;

-- Deliberately install no application-facing RLS policies and grant no table
-- privileges. A future scanner role must be separately designed and reviewed.
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM PUBLIC;
REVOKE ALL ON finance_helper_poc.source_file_scan_attempts FROM finance_helper_app;

CREATE FUNCTION finance_helper_poc.reject_scan_evidence_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog, finance_helper_poc
AS $$
BEGIN
    RAISE EXCEPTION 'source-file scan evidence is append-only'
        USING ERRCODE = '55000';
END;
$$;
REVOKE ALL ON FUNCTION finance_helper_poc.reject_scan_evidence_mutation() FROM PUBLIC;

CREATE TRIGGER source_file_scan_attempts_no_update_delete
    BEFORE UPDATE OR DELETE ON finance_helper_poc.source_file_scan_attempts
    FOR EACH ROW
    EXECUTE FUNCTION finance_helper_poc.reject_scan_evidence_mutation();

-- Synthetic-data POC only. Durable journal for quarantine orphan deletion.
-- Records every inventory candidate before deletion and fences provider deletion
-- receipts with leases. This migration does not provision or invoke cloud services.

CREATE TABLE finance_helper_poc.quarantine_orphan_deletion_journal (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    object_key TEXT NOT NULL
        CHECK (length(object_key) BETWEEN 16 AND 512 AND object_key LIKE 'quarantine/%'),
    object_version TEXT NOT NULL
        CHECK (length(object_version) BETWEEN 1 AND 512 AND object_version <> 'null'),
    object_last_modified_at TIMESTAMPTZ NOT NULL,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    state TEXT NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending', 'registered', 'deleting', 'deleted', 'failed', 'dead_letter')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count BETWEEN 0 AND 5),
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ,
    failure_code TEXT CHECK (failure_code IS NULL OR failure_code ~ '^[a-z0-9_]{1,64}$'),
    provider_receipt_sha256 TEXT
        CHECK (provider_receipt_sha256 IS NULL OR provider_receipt_sha256 ~ '^[0-9a-f]{64}$'),
    provider_deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (object_key, object_version),
    CHECK (
        (state = 'deleting' AND lease_token IS NOT NULL AND lease_expires_at IS NOT NULL)
        OR (state <> 'deleting' AND lease_token IS NULL AND lease_expires_at IS NULL)
    ),
    CHECK (
        (state = 'deleted' AND provider_receipt_sha256 IS NOT NULL AND provider_deleted_at IS NOT NULL)
        OR (state <> 'deleted' AND provider_deleted_at IS NULL)
    )
);

CREATE INDEX quarantine_orphan_journal_claim_idx
    ON finance_helper_poc.quarantine_orphan_deletion_journal
       (state, next_attempt_at, first_seen_at);

ALTER TABLE finance_helper_poc.quarantine_orphan_deletion_journal ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_helper_poc.quarantine_orphan_deletion_journal FORCE ROW LEVEL SECURITY;
CREATE POLICY quarantine_orphan_journal_lifecycle_owner_all
    ON finance_helper_poc.quarantine_orphan_deletion_journal
    FOR ALL TO finance_helper_file_lifecycle_owner
    USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE
    ON finance_helper_poc.quarantine_orphan_deletion_journal
    TO finance_helper_file_lifecycle_owner;

CREATE FUNCTION finance_helper_poc.record_quarantine_orphan_candidate(
    p_object_key TEXT,
    p_object_version TEXT,
    p_object_last_modified_at TIMESTAMPTZ
)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    registered BOOLEAN;
    resulting_state TEXT;
BEGIN
    IF p_object_key IS NULL OR length(p_object_key) NOT BETWEEN 16 AND 512
       OR p_object_key !~ '^quarantine/'
       OR p_object_version IS NULL OR length(p_object_version) NOT BETWEEN 1 AND 512
       OR p_object_version = 'null'
       OR p_object_last_modified_at IS NULL
       OR p_object_last_modified_at > clock_timestamp() + interval '2 minutes'
       OR p_object_last_modified_at > clock_timestamp() - interval '24 hours' THEN
        RAISE EXCEPTION 'orphan candidate identity or age is invalid' USING ERRCODE = '22023';
    END IF;

    registered := finance_helper_poc.is_registered_source_file_object(
        p_object_key, p_object_version
    );
    resulting_state := CASE WHEN registered THEN 'registered' ELSE 'pending' END;

    INSERT INTO finance_helper_poc.quarantine_orphan_deletion_journal (
        object_key, object_version, object_last_modified_at, state
    ) VALUES (
        p_object_key, p_object_version, p_object_last_modified_at, resulting_state
    )
    ON CONFLICT (object_key, object_version) DO UPDATE
       SET last_seen_at = clock_timestamp(),
           updated_at = clock_timestamp(),
           state = CASE
               WHEN quarantine_orphan_deletion_journal.state IN ('deleted', 'deleting', 'dead_letter')
                   THEN quarantine_orphan_deletion_journal.state
               WHEN EXCLUDED.state = 'registered' THEN 'registered'
               ELSE quarantine_orphan_deletion_journal.state
           END
    RETURNING state INTO resulting_state;

    RETURN resulting_state;
END;
$$;
ALTER FUNCTION finance_helper_poc.record_quarantine_orphan_candidate(TEXT, TEXT, TIMESTAMPTZ)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.record_quarantine_orphan_candidate(TEXT, TEXT, TIMESTAMPTZ)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.record_quarantine_orphan_candidate(TEXT, TEXT, TIMESTAMPTZ)
    TO finance_helper_orphan_reconciler_worker;

CREATE FUNCTION finance_helper_poc.claim_quarantine_orphan_deletions(
    p_limit INTEGER DEFAULT 50,
    p_lease_duration INTERVAL DEFAULT interval '5 minutes'
)
RETURNS TABLE (
    journal_id UUID,
    object_key TEXT,
    object_version TEXT,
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
        RAISE EXCEPTION 'orphan deletion claim bounds are invalid' USING ERRCODE = '22023';
    END IF;

    -- Re-check registration at claim time to close the inventory/claim race.
    UPDATE finance_helper_poc.quarantine_orphan_deletion_journal j
       SET state = 'registered', lease_token = NULL, lease_expires_at = NULL,
           updated_at = clock_timestamp()
     WHERE j.state IN ('pending', 'failed', 'deleting')
       AND finance_helper_poc.is_registered_source_file_object(j.object_key, j.object_version);

    UPDATE finance_helper_poc.quarantine_orphan_deletion_journal
       SET state = 'failed', lease_token = NULL, lease_expires_at = NULL,
           failure_code = 'lease_expired',
           next_attempt_at = clock_timestamp(),
           updated_at = clock_timestamp()
     WHERE quarantine_orphan_deletion_journal.state = 'deleting'
       AND quarantine_orphan_deletion_journal.lease_expires_at < clock_timestamp()
       AND quarantine_orphan_deletion_journal.attempt_count < 5;

    UPDATE finance_helper_poc.quarantine_orphan_deletion_journal
       SET state = 'dead_letter', lease_token = NULL, lease_expires_at = NULL,
           failure_code = 'retry_exhausted', updated_at = clock_timestamp()
     WHERE quarantine_orphan_deletion_journal.state IN ('failed', 'deleting')
       AND quarantine_orphan_deletion_journal.attempt_count >= 5
       AND (quarantine_orphan_deletion_journal.state <> 'deleting'
            OR quarantine_orphan_deletion_journal.lease_expires_at < clock_timestamp());

    RETURN QUERY
    WITH candidates AS (
        SELECT j.id
          FROM finance_helper_poc.quarantine_orphan_deletion_journal j
         WHERE j.state IN ('pending', 'failed')
           AND j.attempt_count < 5
           AND j.next_attempt_at <= clock_timestamp()
           AND j.first_seen_at <= clock_timestamp() - interval '24 hours'
           AND j.object_last_modified_at <= clock_timestamp() - interval '24 hours'
         ORDER BY j.next_attempt_at, j.first_seen_at, j.id
         LIMIT p_limit
         FOR UPDATE SKIP LOCKED
    ), claimed AS (
        UPDATE finance_helper_poc.quarantine_orphan_deletion_journal j
           SET state = 'deleting',
               attempt_count = j.attempt_count + 1,
               lease_token = gen_random_uuid(),
               lease_expires_at = clock_timestamp() + p_lease_duration,
               failure_code = NULL,
               updated_at = clock_timestamp()
          FROM candidates c
         WHERE j.id = c.id
        RETURNING j.id, j.object_key, j.object_version, j.lease_token, j.lease_expires_at
    )
    SELECT * FROM claimed;
END;
$$;
ALTER FUNCTION finance_helper_poc.claim_quarantine_orphan_deletions(INTEGER, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.claim_quarantine_orphan_deletions(INTEGER, INTERVAL)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.claim_quarantine_orphan_deletions(INTEGER, INTERVAL)
    TO finance_helper_orphan_reconciler_worker;

CREATE FUNCTION finance_helper_poc.complete_quarantine_orphan_deletion(
    p_journal_id UUID,
    p_lease_token UUID,
    p_deleted_object_version TEXT,
    p_provider_receipt_sha256 TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    journal_row finance_helper_poc.quarantine_orphan_deletion_journal%ROWTYPE;
BEGIN
    SELECT * INTO journal_row
      FROM finance_helper_poc.quarantine_orphan_deletion_journal
     WHERE id = p_journal_id
     FOR UPDATE;
    IF NOT FOUND OR journal_row.state <> 'deleting'
       OR journal_row.lease_token IS DISTINCT FROM p_lease_token
       OR journal_row.lease_expires_at <= clock_timestamp() THEN
        RETURN false;
    END IF;
    IF finance_helper_poc.is_registered_source_file_object(
        journal_row.object_key, journal_row.object_version
    ) THEN
        UPDATE finance_helper_poc.quarantine_orphan_deletion_journal
           SET state = 'registered', lease_token = NULL, lease_expires_at = NULL,
               updated_at = clock_timestamp()
         WHERE id = p_journal_id;
        RETURN false;
    END IF;
    IF p_deleted_object_version IS DISTINCT FROM journal_row.object_version
       OR p_provider_receipt_sha256 IS NULL
       OR p_provider_receipt_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'provider deletion receipt is incomplete or mismatched'
            USING ERRCODE = '23514';
    END IF;
    UPDATE finance_helper_poc.quarantine_orphan_deletion_journal
       SET state = 'deleted', lease_token = NULL, lease_expires_at = NULL,
           provider_receipt_sha256 = p_provider_receipt_sha256,
           provider_deleted_at = clock_timestamp(), failure_code = NULL,
           updated_at = clock_timestamp()
     WHERE id = p_journal_id;
    RETURN true;
END;
$$;
ALTER FUNCTION finance_helper_poc.complete_quarantine_orphan_deletion(UUID, UUID, TEXT, TEXT)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.complete_quarantine_orphan_deletion(UUID, UUID, TEXT, TEXT)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.complete_quarantine_orphan_deletion(UUID, UUID, TEXT, TEXT)
    TO finance_helper_orphan_reconciler_worker;

CREATE FUNCTION finance_helper_poc.fail_quarantine_orphan_deletion(
    p_journal_id UUID,
    p_lease_token UUID,
    p_failure_code TEXT,
    p_retry_after INTERVAL DEFAULT interval '5 minutes'
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, finance_helper_poc
AS $$
DECLARE
    next_attempt INTEGER;
BEGIN
    IF p_failure_code IS NULL OR p_failure_code !~ '^[a-z0-9_]{1,64}$'
       OR p_retry_after IS NULL OR p_retry_after < interval '0'
       OR p_retry_after > interval '24 hours' THEN
        RAISE EXCEPTION 'orphan deletion retry metadata is invalid' USING ERRCODE = '22023';
    END IF;
    UPDATE finance_helper_poc.quarantine_orphan_deletion_journal
       SET state = CASE WHEN attempt_count >= 5 THEN 'dead_letter' ELSE 'failed' END,
           lease_token = NULL, lease_expires_at = NULL,
           next_attempt_at = clock_timestamp() + p_retry_after,
           failure_code = p_failure_code,
           updated_at = clock_timestamp()
     WHERE id = p_journal_id
       AND state = 'deleting'
       AND lease_token = p_lease_token
       AND lease_expires_at > clock_timestamp()
    RETURNING attempt_count INTO next_attempt;
    RETURN next_attempt IS NOT NULL;
END;
$$;
ALTER FUNCTION finance_helper_poc.fail_quarantine_orphan_deletion(UUID, UUID, TEXT, INTERVAL)
    OWNER TO finance_helper_file_lifecycle_owner;
REVOKE ALL ON FUNCTION finance_helper_poc.fail_quarantine_orphan_deletion(UUID, UUID, TEXT, INTERVAL)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION finance_helper_poc.fail_quarantine_orphan_deletion(UUID, UUID, TEXT, INTERVAL)
    TO finance_helper_orphan_reconciler_worker;

COMMENT ON TABLE finance_helper_poc.quarantine_orphan_deletion_journal IS
    'Durable synthetic-POC inventory and deletion evidence for unregistered immutable quarantine object versions; provider operations remain external.';

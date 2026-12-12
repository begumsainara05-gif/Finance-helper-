BEGIN;

-- Exercise the journal only through the isolated orphan-worker functions.
SET LOCAL ROLE finance_helper_orphan_reconciler_worker;
DO $$
DECLARE
    state_value TEXT;
    claim_row RECORD;
BEGIN
    state_value := finance_helper_poc.record_quarantine_orphan_candidate(
        'quarantine/00000000-0000-4000-8000-000000000026/synthetic-orphan',
        'synthetic-orphan-version',
        clock_timestamp() - interval '48 hours'
    );
    IF state_value <> 'pending' THEN
        RAISE EXCEPTION 'unregistered old object was not journaled as pending';
    END IF;

    IF finance_helper_poc.record_quarantine_orphan_candidate(
        'quarantine/00000000-0000-4000-8000-000000000026/synthetic-orphan',
        'synthetic-orphan-version',
        clock_timestamp() - interval '48 hours'
    ) <> 'pending' THEN
        RAISE EXCEPTION 'repeated inventory did not preserve pending journal state';
    END IF;

    SELECT * INTO claim_row
      FROM finance_helper_poc.claim_quarantine_orphan_deletions(1, interval '5 minutes');
    IF claim_row.journal_id IS NOT NULL THEN
        RAISE EXCEPTION 'newly observed orphan bypassed the 24-hour observation grace';
    END IF;
END;
$$;
RESET ROLE;

-- Simulate an object that has remained unregistered for the full observation grace.
UPDATE finance_helper_poc.quarantine_orphan_deletion_journal
   SET first_seen_at = clock_timestamp() - interval '25 hours',
       next_attempt_at = clock_timestamp()
 WHERE object_key = 'quarantine/00000000-0000-4000-8000-000000000026/synthetic-orphan'
   AND object_version = 'synthetic-orphan-version';

SET LOCAL ROLE finance_helper_orphan_reconciler_worker;
DO $$
DECLARE
    claim_row RECORD;
    stale_result BOOLEAN;
    failure_result BOOLEAN;
BEGIN
    SELECT * INTO claim_row
      FROM finance_helper_poc.claim_quarantine_orphan_deletions(1, interval '5 minutes');
    IF claim_row.journal_id IS NULL
       OR claim_row.object_version <> 'synthetic-orphan-version'
       OR claim_row.lease_token IS NULL THEN
        RAISE EXCEPTION 'aged orphan was not claimed with a fenced lease';
    END IF;

    stale_result := finance_helper_poc.complete_quarantine_orphan_deletion(
        claim_row.journal_id, gen_random_uuid(),
        'synthetic-orphan-version', repeat('a', 64)
    );
    IF stale_result THEN
        RAISE EXCEPTION 'stale lease token completed orphan deletion';
    END IF;

    BEGIN
        PERFORM finance_helper_poc.complete_quarantine_orphan_deletion(
            claim_row.journal_id, claim_row.lease_token,
            'different-object-version', repeat('a', 64)
        );
        RAISE EXCEPTION 'mismatched provider version was accepted';
    EXCEPTION WHEN SQLSTATE '23514' THEN
        NULL;
    END;

    failure_result := finance_helper_poc.fail_quarantine_orphan_deletion(
        claim_row.journal_id, claim_row.lease_token,
        'synthetic_provider_timeout', interval '0 seconds'
    );
    IF NOT failure_result THEN
        RAISE EXCEPTION 'active lease failure was not recorded';
    END IF;
END;
$$;
RESET ROLE;

-- Retry the same journal entry and persist exact-version provider receipt evidence.
UPDATE finance_helper_poc.quarantine_orphan_deletion_journal
   SET next_attempt_at = clock_timestamp()
 WHERE object_key = 'quarantine/00000000-0000-4000-8000-000000000026/synthetic-orphan'
   AND object_version = 'synthetic-orphan-version';

SET LOCAL ROLE finance_helper_orphan_reconciler_worker;
DO $$
DECLARE
    claim_row RECORD;
    completed BOOLEAN;
BEGIN
    SELECT * INTO claim_row
      FROM finance_helper_poc.claim_quarantine_orphan_deletions(1, interval '5 minutes');
    IF claim_row.journal_id IS NULL THEN
        RAISE EXCEPTION 'failed orphan was not retryable';
    END IF;
    completed := finance_helper_poc.complete_quarantine_orphan_deletion(
        claim_row.journal_id, claim_row.lease_token,
        'synthetic-orphan-version', repeat('b', 64)
    );
    IF NOT completed THEN
        RAISE EXCEPTION 'valid exact-version deletion receipt was not persisted';
    END IF;
END;
$$;
RESET ROLE;

DO $$
DECLARE
    state_value TEXT;
    attempt_value INTEGER;
    receipt_value TEXT;
BEGIN
    SELECT state, attempt_count, provider_receipt_sha256
      INTO state_value, attempt_value, receipt_value
      FROM finance_helper_poc.quarantine_orphan_deletion_journal
     WHERE object_key = 'quarantine/00000000-0000-4000-8000-000000000026/synthetic-orphan'
       AND object_version = 'synthetic-orphan-version';
    IF state_value <> 'deleted' OR attempt_value <> 2 OR receipt_value <> repeat('b', 64) THEN
        RAISE EXCEPTION 'durable orphan deletion evidence is incomplete';
    END IF;
    IF has_table_privilege(
        'finance_helper_orphan_reconciler_worker',
        'finance_helper_poc.quarantine_orphan_deletion_journal',
        'SELECT'
    ) THEN
        RAISE EXCEPTION 'orphan worker must not access journal table directly';
    END IF;
    IF NOT has_function_privilege(
        'finance_helper_orphan_reconciler_worker',
        'finance_helper_poc.claim_quarantine_orphan_deletions(integer,interval)',
        'EXECUTE'
    ) THEN
        RAISE EXCEPTION 'orphan worker cannot claim journal work';
    END IF;
END;
$$;

ROLLBACK;

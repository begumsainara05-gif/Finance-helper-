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


-- Exercise lease-expiry recovery with a fresh fencing token.
CREATE TEMP TABLE orphan_expiry_claim (
    journal_id UUID NOT NULL,
    old_lease_token UUID NOT NULL
) ON COMMIT DROP;
GRANT INSERT, SELECT ON orphan_expiry_claim TO finance_helper_orphan_reconciler_worker;

SET LOCAL ROLE finance_helper_orphan_reconciler_worker;
DO $$
DECLARE
    state_value TEXT;
BEGIN
    state_value := finance_helper_poc.record_quarantine_orphan_candidate(
        'quarantine/00000000-0000-4000-8000-000000000026/expired-lease',
        'synthetic-expired-lease-version',
        clock_timestamp() - interval '48 hours'
    );
    IF state_value <> 'pending' THEN
        RAISE EXCEPTION 'expired-lease candidate was not journaled';
    END IF;
END;
$$;
RESET ROLE;

UPDATE finance_helper_poc.quarantine_orphan_deletion_journal
   SET first_seen_at = clock_timestamp() - interval '25 hours'
 WHERE object_key = 'quarantine/00000000-0000-4000-8000-000000000026/expired-lease'
   AND object_version = 'synthetic-expired-lease-version';

SET LOCAL ROLE finance_helper_orphan_reconciler_worker;
DO $$
DECLARE
    claim_row RECORD;
BEGIN
    SELECT * INTO claim_row
      FROM finance_helper_poc.claim_quarantine_orphan_deletions(1, interval '5 minutes');
    IF claim_row.journal_id IS NULL THEN
        RAISE EXCEPTION 'aged expired-lease candidate was not claimed';
    END IF;
    INSERT INTO orphan_expiry_claim(journal_id, old_lease_token)
    VALUES (claim_row.journal_id, claim_row.lease_token);
END;
$$;
RESET ROLE;

UPDATE finance_helper_poc.quarantine_orphan_deletion_journal j
   SET lease_expires_at = clock_timestamp() - interval '1 second'
  FROM orphan_expiry_claim c
 WHERE j.id = c.journal_id;

SET LOCAL ROLE finance_helper_orphan_reconciler_worker;
DO $$
DECLARE
    prior_claim RECORD;
    new_claim RECORD;
    stale_result BOOLEAN;
    completed BOOLEAN;
BEGIN
    SELECT * INTO prior_claim FROM orphan_expiry_claim LIMIT 1;
    SELECT * INTO new_claim
      FROM finance_helper_poc.claim_quarantine_orphan_deletions(1, interval '5 minutes');
    IF new_claim.journal_id IS DISTINCT FROM prior_claim.journal_id
       OR new_claim.lease_token IS NULL
       OR new_claim.lease_token = prior_claim.old_lease_token THEN
        RAISE EXCEPTION 'expired lease was not reclaimed with a fresh token';
    END IF;
    stale_result := finance_helper_poc.complete_quarantine_orphan_deletion(
        prior_claim.journal_id, prior_claim.old_lease_token,
        'synthetic-expired-lease-version', repeat('c', 64)
    );
    IF stale_result THEN
        RAISE EXCEPTION 'expired lease token completed reclaimed work';
    END IF;
    completed := finance_helper_poc.complete_quarantine_orphan_deletion(
        new_claim.journal_id, new_claim.lease_token,
        'synthetic-expired-lease-version', repeat('d', 64)
    );
    IF NOT completed THEN
        RAISE EXCEPTION 'fresh reclaimed lease could not complete';
    END IF;
END;
$$;
RESET ROLE;

-- Five failed claims must move a candidate to terminal dead_letter.
SET LOCAL ROLE finance_helper_orphan_reconciler_worker;
DO $$
DECLARE
    state_value TEXT;
    claim_row RECORD;
    attempt INTEGER;
    failed BOOLEAN;
BEGIN
    state_value := finance_helper_poc.record_quarantine_orphan_candidate(
        'quarantine/00000000-0000-4000-8000-000000000026/dead-letter',
        'synthetic-dead-letter-version',
        clock_timestamp() - interval '48 hours'
    );
    IF state_value <> 'pending' THEN
        RAISE EXCEPTION 'dead-letter candidate was not journaled';
    END IF;
END;
$$;
RESET ROLE;

UPDATE finance_helper_poc.quarantine_orphan_deletion_journal
   SET first_seen_at = clock_timestamp() - interval '25 hours',
       next_attempt_at = clock_timestamp()
 WHERE object_key = 'quarantine/00000000-0000-4000-8000-000000000026/dead-letter'
   AND object_version = 'synthetic-dead-letter-version';

SET LOCAL ROLE finance_helper_orphan_reconciler_worker;
DO $$
DECLARE
    claim_row RECORD;
    attempt INTEGER;
    failed BOOLEAN;
BEGIN
    FOR attempt IN 1..5 LOOP
        SELECT * INTO claim_row
          FROM finance_helper_poc.claim_quarantine_orphan_deletions(1, interval '5 minutes');
        IF claim_row.journal_id IS NULL THEN
            RAISE EXCEPTION 'dead-letter retry % was not claimable', attempt;
        END IF;
        failed := finance_helper_poc.fail_quarantine_orphan_deletion(
            claim_row.journal_id, claim_row.lease_token,
            'synthetic_provider_failure', interval '0 seconds'
        );
        IF NOT failed THEN
            RAISE EXCEPTION 'dead-letter retry % failure was not persisted', attempt;
        END IF;
    END LOOP;
END;
$$;
RESET ROLE;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM finance_helper_poc.quarantine_orphan_deletion_journal
         WHERE object_key = 'quarantine/00000000-0000-4000-8000-000000000026/dead-letter'
           AND object_version = 'synthetic-dead-letter-version'
           AND state = 'dead_letter'
           AND attempt_count = 5
    ) THEN
        RAISE EXCEPTION 'orphan deletion did not dead-letter after five failed claims';
    END IF;
END;
$$;

ROLLBACK;

-- Synthetic assertions for the restricted identity resolver role.
-- Run after 011_identity_resolver_role.sql in a disposable PostgreSQL database.

INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
VALUES
    ('12000000-0000-4000-8000-000000000001',
     'https://finance-helper.invalid/test-issuer', 'resolver-subject-a'),
    ('12000000-0000-4000-8000-000000000002',
     'https://finance-helper.invalid/test-issuer', 'resolver-subject-b')
ON CONFLICT (issuer, subject) DO NOTHING;

BEGIN;
SET LOCAL ROLE finance_helper_identity_resolver;
SELECT set_config('app.verified_issuer', 'https://finance-helper.invalid/test-issuer', true);
SELECT set_config('app.verified_subject', 'resolver-subject-b', true);
DO $$
DECLARE mapped_user UUID; visible_identities INTEGER;
BEGIN
    SELECT user_id INTO mapped_user
      FROM finance_helper_poc.external_identities
     WHERE issuer = current_setting('app.verified_issuer')
       AND subject = current_setting('app.verified_subject');
    SELECT count(*) INTO visible_identities FROM finance_helper_poc.external_identities;
    IF mapped_user <> '12000000-0000-4000-8000-000000000002' OR visible_identities <> 1 THEN
        RAISE EXCEPTION 'FAIL: resolver exposed or mapped an identity outside verified issuer+subject';
    END IF;
END $$;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000002', true);
DO $$
DECLARE visible_memberships INTEGER; visible_orgs INTEGER;
BEGIN
    SELECT count(*) INTO visible_memberships FROM finance_helper_poc.memberships;
    SELECT count(*) INTO visible_orgs FROM finance_helper_poc.organizations;
    IF visible_memberships <> 1 OR visible_orgs <> 1 THEN
        RAISE EXCEPTION 'FAIL: resolver did not limit results to active memberships';
    END IF;
END $$;
COMMIT;

BEGIN;
SET LOCAL ROLE finance_helper_identity_resolver;
SELECT set_config('app.verified_issuer', 'https://attacker.invalid/issuer', true);
SELECT set_config('app.verified_subject', 'resolver-subject-b', true);
DO $$
DECLARE visible_identities INTEGER;
BEGIN
    SELECT count(*) INTO visible_identities FROM finance_helper_poc.external_identities;
    IF visible_identities <> 0 THEN
        RAISE EXCEPTION 'FAIL: wrong issuer exposed an external identity';
    END IF;
END $$;
COMMIT;

BEGIN;
SET LOCAL ROLE finance_helper_identity_resolver;
SELECT set_config('app.current_user_id', '12000000-0000-4000-8000-000000000001', true);
DO $$
DECLARE visible_memberships INTEGER;
BEGIN
    SELECT count(*) INTO visible_memberships FROM finance_helper_poc.memberships;
    IF visible_memberships <> 0 THEN
        RAISE EXCEPTION 'FAIL: revoked membership remained visible to resolver';
    END IF;
END $$;
COMMIT;

BEGIN;
SET LOCAL ROLE finance_helper_app;
SELECT set_config('app.verified_issuer', 'https://finance-helper.invalid/test-issuer', true);
SELECT set_config('app.verified_subject', 'resolver-subject-b', true);
DO $$
BEGIN
    BEGIN
        PERFORM 1 FROM finance_helper_poc.external_identities;
        RAISE EXCEPTION 'FAIL: application role unexpectedly read identity mappings';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS: application role cannot read global identity mappings';
    END;
END $$;
COMMIT;

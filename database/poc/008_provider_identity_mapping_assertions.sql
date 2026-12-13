-- Synthetic identity-mapping assertions. Run after 001..007 in a disposable DB.
-- Fixtures are the fabricated users inserted by 004_tenant_rls_assertions.sql.

BEGIN;

INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject) VALUES
    ('12000000-0000-4000-8000-000000000001',
     'https://identity.example.test/issuer-a', 'subject-shared'),
    ('12000000-0000-4000-8000-000000000001',
     'https://identity.example.test/issuer-b', 'subject-shared'),
    ('12000000-0000-4000-8000-000000000002',
     'https://identity.example.test/issuer-a', 'subject-user-b');

DO $$
DECLARE identity_count INTEGER; distinct_user_count INTEGER;
BEGIN
    SELECT count(*) INTO identity_count
      FROM finance_helper_poc.external_identities
     WHERE user_id = '12000000-0000-4000-8000-000000000001';
    IF identity_count <> 2 THEN
        RAISE EXCEPTION 'FAIL: one internal user should support multiple issuer identities';
    END IF;

    SELECT count(DISTINCT user_id) INTO distinct_user_count
      FROM finance_helper_poc.external_identities
     WHERE issuer = 'https://identity.example.test/issuer-a'
       AND subject = 'subject-shared';
    IF distinct_user_count <> 1 THEN
        RAISE EXCEPTION 'FAIL: issuer+subject did not resolve to exactly one internal user';
    END IF;

    RAISE NOTICE 'PASS: one internal user can link identities from distinct issuers';
    RAISE NOTICE 'PASS: identical subjects from distinct issuers remain distinct identities';
END $$;

DO $$
BEGIN
    BEGIN
        INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
        VALUES (
            '12000000-0000-4000-8000-000000000002',
            'https://identity.example.test/issuer-a',
            'subject-shared'
        );
        RAISE EXCEPTION 'FAIL: duplicate issuer+subject was linked to a second user';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'PASS: issuer+subject cannot map to two internal users';
    END;

    BEGIN
        INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
        VALUES (
            '12000000-0000-4000-8000-000000000099',
            'https://identity.example.test/issuer-c',
            'nonexistent-user'
        );
        RAISE EXCEPTION 'FAIL: external identity linked to a nonexistent internal user';
    EXCEPTION WHEN foreign_key_violation THEN
        RAISE NOTICE 'PASS: external identity requires an existing internal user';
    END;
END $$;

ROLLBACK;

-- SUPABASE-MANAGED POSTGRES ROLE MODEL POC ONLY.
-- Apply after database/poc/001..026 in a disposable database.
-- This creates a passwordless LOGIN role; configure its password out-of-band
-- with a password manager before any connection attempt. Never commit passwords.
-- Not a production migration and not approved for the live Supabase project.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'finance_helper_api') THEN
        CREATE ROLE finance_helper_api
            LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    ELSE
        ALTER ROLE finance_helper_api
            LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;
END
$$;

-- The login principal deliberately inherits no privileges. It can SET LOCAL ROLE
-- to exactly one of these constrained groups inside an explicit transaction.
-- The API repository already uses SET LOCAL ROLE for resolver and app phases.
GRANT finance_helper_app TO finance_helper_api;
GRANT finance_helper_identity_resolver TO finance_helper_api;

-- Do not grant the login principal direct schema/table privileges or ownership.
REVOKE ALL ON SCHEMA finance_helper_poc FROM finance_helper_api;
REVOKE ALL ON ALL TABLES IN SCHEMA finance_helper_poc FROM finance_helper_api;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA finance_helper_poc FROM finance_helper_api;

-- Defense-in-depth attributes: this role must never own tenant tables or bypass RLS.
ALTER ROLE finance_helper_api
    CONNECTION LIMIT 5
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;

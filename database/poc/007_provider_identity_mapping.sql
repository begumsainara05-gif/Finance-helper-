-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY.
-- Run after 001..006 in a disposable PostgreSQL database.
-- Replaces the POC's single-provider subject field with issuer-scoped identities.
-- This is not an application or production migration.

ALTER TABLE finance_helper_poc.users
    DROP COLUMN identity_subject;

CREATE TABLE finance_helper_poc.external_identities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL
        REFERENCES finance_helper_poc.users(id) ON DELETE RESTRICT,
    issuer TEXT NOT NULL CHECK (length(trim(issuer)) BETWEEN 1 AND 500),
    subject TEXT NOT NULL CHECK (length(trim(subject)) BETWEEN 1 AND 255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (issuer, subject),
    UNIQUE (user_id, issuer, subject)
);

CREATE INDEX external_identities_user_idx
    ON finance_helper_poc.external_identities (user_id);

REVOKE ALL ON finance_helper_poc.external_identities FROM PUBLIC;

-- Deliberately grant no direct application access in this POC.
-- A future API integration must resolve issuer+subject only after token
-- verification, then apply active membership checks in the same trusted
-- server-side request/transaction boundary. Do not link accounts by email.

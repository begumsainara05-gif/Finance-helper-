-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY.
-- Do not use for production or real taxpayer data.
-- Run only in a disposable PostgreSQL database after reviewing database/poc/README.md.
-- This is a schema/constraint experiment, not an approved application migration.
CREATE SCHEMA finance_helper_poc;

CREATE TABLE finance_helper_poc.organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 160),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'suspended', 'closed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Stores only an opaque identity-provider subject; never passwords or tokens.
CREATE TABLE finance_helper_poc.users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    identity_subject TEXT NOT NULL UNIQUE CHECK (length(trim(identity_subject)) BETWEEN 1 AND 255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE finance_helper_poc.memberships (
    organization_id UUID NOT NULL REFERENCES finance_helper_poc.organizations(id),
    user_id UUID NOT NULL REFERENCES finance_helper_poc.users(id),
    role TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'staff', 'viewer')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('invited', 'active', 'suspended', 'revoked')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, user_id)
);
CREATE INDEX memberships_user_status_idx
    ON finance_helper_poc.memberships (user_id, status);

CREATE TABLE finance_helper_poc.clients (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES finance_helper_poc.organizations(id),
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) BETWEEN 1 AND 200),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'archived')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, id)
);
CREATE INDEX clients_org_status_created_idx
    ON finance_helper_poc.clients (organization_id, status, created_at DESC);

CREATE TABLE finance_helper_poc.import_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    idempotency_key TEXT NOT NULL CHECK (length(idempotency_key) BETWEEN 1 AND 160),
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'completed', 'failed', 'cancelled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, idempotency_key),
    UNIQUE (organization_id, client_id, id),
    FOREIGN KEY (organization_id, client_id)
        REFERENCES finance_helper_poc.clients (organization_id, id)
);

CREATE TABLE finance_helper_poc.source_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    import_job_id UUID NOT NULL,
    source_row_number INTEGER NOT NULL CHECK (source_row_number > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, import_job_id, source_row_number),
    FOREIGN KEY (organization_id, client_id)
        REFERENCES finance_helper_poc.clients (organization_id, id),
    FOREIGN KEY (organization_id, client_id, import_job_id)
        REFERENCES finance_helper_poc.import_jobs (organization_id, client_id, id)
);

CREATE TABLE finance_helper_poc.reconciliation_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    idempotency_key TEXT NOT NULL CHECK (length(idempotency_key) BETWEEN 1 AND 160),
    rules_version TEXT NOT NULL CHECK (length(trim(rules_version)) BETWEEN 1 AND 80),
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'completed', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, client_id, id),
    UNIQUE (organization_id, idempotency_key),
    FOREIGN KEY (organization_id, client_id)
        REFERENCES finance_helper_poc.clients (organization_id, id)
);

CREATE TABLE finance_helper_poc.exception_cases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    reconciliation_run_id UUID NOT NULL,
    case_key TEXT NOT NULL CHECK (length(case_key) BETWEEN 1 AND 160),
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'in_review', 'resolved', 'dismissed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, reconciliation_run_id, case_key),
    FOREIGN KEY (organization_id, client_id)
        REFERENCES finance_helper_poc.clients (organization_id, id),
    FOREIGN KEY (organization_id, client_id, reconciliation_run_id)
        REFERENCES finance_helper_poc.reconciliation_runs (organization_id, client_id, id)
);

CREATE INDEX import_jobs_client_status_created_idx
    ON finance_helper_poc.import_jobs (organization_id, client_id, status, created_at DESC);
CREATE INDEX reconciliation_runs_client_created_idx
    ON finance_helper_poc.reconciliation_runs (organization_id, client_id, created_at DESC);
CREATE INDEX exception_cases_queue_idx
    ON finance_helper_poc.exception_cases (organization_id, client_id, status, created_at DESC);

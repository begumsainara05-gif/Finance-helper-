-- EXPERIMENTAL SYNTHETIC-DATA POC ONLY.
-- Adds immutable reconciliation output and review/audit history to the isolated POC.
-- Do not apply to production. Run only after 001..004 in a disposable PostgreSQL database.

ALTER TABLE finance_helper_poc.exception_cases
    ADD CONSTRAINT exception_cases_org_client_id_unique
    UNIQUE (organization_id, client_id, id);

CREATE TABLE finance_helper_poc.match_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    reconciliation_run_id UUID NOT NULL,
    result_key TEXT NOT NULL CHECK (length(trim(result_key)) BETWEEN 1 AND 180),
    category TEXT NOT NULL CHECK (category IN (
        'exact_match', 'probable_match', 'partial_match',
        'missing_in_purchase_register', 'missing_in_gstr2b',
        'duplicate_candidate', 'needs_review'
    )),
    rule_id TEXT NOT NULL CHECK (length(trim(rule_id)) BETWEEN 1 AND 100),
    requires_manual_review BOOLEAN NOT NULL DEFAULT TRUE,
    review_reason TEXT CHECK (review_reason IS NULL OR length(review_reason) <= 1000),
    gstr2b_source_rows INTEGER[] NOT NULL DEFAULT '{}',
    purchase_source_rows INTEGER[] NOT NULL DEFAULT '{}',
    differences JSONB NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(differences) = 'array'),
    explanation TEXT NOT NULL CHECK (length(trim(explanation)) BETWEEN 1 AND 2000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, reconciliation_run_id, result_key),
    FOREIGN KEY (organization_id, client_id, reconciliation_run_id)
        REFERENCES finance_helper_poc.reconciliation_runs (organization_id, client_id, id)
);

CREATE TABLE finance_helper_poc.case_comments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    exception_case_id UUID NOT NULL,
    author_user_id UUID NOT NULL,
    body TEXT NOT NULL CHECK (length(trim(body)) BETWEEN 1 AND 4000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (organization_id, client_id, exception_case_id)
        REFERENCES finance_helper_poc.exception_cases (organization_id, client_id, id),
    FOREIGN KEY (organization_id, author_user_id)
        REFERENCES finance_helper_poc.memberships (organization_id, user_id)
);

-- Assignment changes are append-only events, not destructive overwrites.
CREATE TABLE finance_helper_poc.exception_assignment_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    client_id UUID NOT NULL,
    exception_case_id UUID NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('assigned', 'unassigned')),
    assignee_user_id UUID,
    changed_by_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        (action = 'assigned' AND assignee_user_id IS NOT NULL)
        OR (action = 'unassigned' AND assignee_user_id IS NULL)
    ),
    FOREIGN KEY (organization_id, client_id, exception_case_id)
        REFERENCES finance_helper_poc.exception_cases (organization_id, client_id, id),
    FOREIGN KEY (organization_id, assignee_user_id)
        REFERENCES finance_helper_poc.memberships (organization_id, user_id),
    FOREIGN KEY (organization_id, changed_by_user_id)
        REFERENCES finance_helper_poc.memberships (organization_id, user_id)
);

CREATE TABLE finance_helper_poc.audit_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES finance_helper_poc.organizations(id),
    actor_user_id UUID NOT NULL,
    event_type TEXT NOT NULL CHECK (length(trim(event_type)) BETWEEN 1 AND 120),
    entity_type TEXT NOT NULL CHECK (entity_type IN (
        'client', 'import_job', 'reconciliation_run', 'match_result',
        'exception_case', 'case_comment', 'assignment'
    )),
    entity_id UUID NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(payload) = 'object'),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (organization_id, actor_user_id)
        REFERENCES finance_helper_poc.memberships (organization_id, user_id)
);

CREATE INDEX match_results_run_idx
    ON finance_helper_poc.match_results (organization_id, client_id, reconciliation_run_id);
CREATE INDEX case_comments_case_created_idx
    ON finance_helper_poc.case_comments (organization_id, client_id, exception_case_id, created_at);
CREATE INDEX assignment_events_case_created_idx
    ON finance_helper_poc.exception_assignment_events
       (organization_id, client_id, exception_case_id, created_at DESC);
CREATE INDEX audit_events_org_occurred_idx
    ON finance_helper_poc.audit_events (organization_id, occurred_at DESC);

DO $$
DECLARE table_name TEXT;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'match_results', 'case_comments', 'exception_assignment_events', 'audit_events'
    ]
    LOOP
        EXECUTE format('ALTER TABLE finance_helper_poc.%I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE finance_helper_poc.%I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format(
            'CREATE POLICY tenant_member_scope ON finance_helper_poc.%I
             FOR ALL TO finance_helper_app
             USING (
                 organization_id = NULLIF(current_setting(''app.current_organization_id'', true), '''')::uuid
                 AND EXISTS (
                     SELECT 1 FROM finance_helper_poc.memberships AS m
                     WHERE m.organization_id = %I.organization_id
                       AND m.user_id = NULLIF(current_setting(''app.current_user_id'', true), '''')::uuid
                       AND m.status = ''active''
                 )
             )
             WITH CHECK (
                 organization_id = NULLIF(current_setting(''app.current_organization_id'', true), '''')::uuid
                 AND EXISTS (
                     SELECT 1 FROM finance_helper_poc.memberships AS m
                     WHERE m.organization_id = %I.organization_id
                       AND m.user_id = NULLIF(current_setting(''app.current_user_id'', true), '''')::uuid
                       AND m.status = ''active''
                 )
             )',
            table_name, table_name, table_name
        );
    END LOOP;
END $$;

REVOKE ALL ON finance_helper_poc.match_results,
    finance_helper_poc.case_comments,
    finance_helper_poc.exception_assignment_events,
    finance_helper_poc.audit_events FROM PUBLIC;

-- Ordinary application access is append/read only for trace and audit records.
GRANT SELECT, INSERT ON finance_helper_poc.match_results,
    finance_helper_poc.case_comments,
    finance_helper_poc.exception_assignment_events,
    finance_helper_poc.audit_events TO finance_helper_app;

-- No UPDATE or DELETE grants are intentionally issued on these append-only tables.

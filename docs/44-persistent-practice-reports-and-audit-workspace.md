# Persistent Practice Reports and Audit Workspace

- Status: **development-only synthetic-data integration**
- Depends on: verified OIDC session, selected active organization, persistent client/import/reconciliation APIs and role-authorized audit history.

## Reports

- The authenticated Reports screen loads up to 100 tenant-visible client names and up to 100 recent reconciliation runs for the selected organization.
- Runs are listed with client name, creation time, rules version, status and classification count.
- Selecting a run fetches saved classification details and displays invoice reference, supplier GSTIN, difference fields and source-row lineage.
- Result detail is paginated in 100-row pages.
- CSV export fetches all pages in bounded batches of five concurrent requests, up to 10,000 classifications. Larger exports fail with an explicit limit instead of silently truncating.
- CSV fields are quoted, formula-like values are prefixed safely, and the file uses UTF-8 BOM and CRLF line endings.

## Activity and audit

- The activity panel reads the organization's append-only audit events through the existing `audit.read` permission.
- It is read-only and does not expose provider subject identifiers or allow event changes.
- Audit access errors are displayed separately; a role that can read reconciliation runs but not audit history can still use Reports.
- Tenant data is cleared from the component before loading a different selected organization.

## Boundaries

- Reports are read from saved run results and their persisted source-row lineage; they are not tax opinions or ITC eligibility decisions.
- This screen does not create or change runs, imports, exceptions, memberships or audit events.
- The existing experimental endpoints and schema remain development-only. Use synthetic records only.
- Production migrations, backups/restore, secure file storage/quarantine, CA-reviewed GST rules and deployment hardening remain separate release gates.

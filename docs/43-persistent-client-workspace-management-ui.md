# Persistent Client Workspace Management UI

- Status: **development-only synthetic-data integration**
- Depends on: verified OIDC session, selected active organization, same-transaction tenant authorization, and the client persistence API.

## User-facing workflow

- The Clients screen loads the selected organization's saved client workspaces from `GET /api/v1/clients`.
- Users can search by client name, filter active or archived workspaces, and navigate bounded 25-record pages.
- Owners and admins can create a workspace using a normalized client name and archive active workspaces.
- Read-only roles see the list but do not receive create/archive controls. The API still enforces `clients.manage` independently.
- Successful creation and first-time archival are audit-logged in the same database transaction as the mutation.
- Refresh, loading, error, empty and authorization-failure states are explicit.
- The client record currently stores only an internal ID, display name, status and creation timestamp. GSTIN, address, contact details and tax data are not collected by this screen.

## API behavior

- `GET /api/v1/clients?limit=25&offset=0&search=...&status=active|archived`
- The response includes `items`, `total_count`, `limit` and `offset`.
- Search is bounded to 100 characters and treats SQL wildcard characters as literal input.
- Status is allowlisted; pagination is bounded server-side.
- `POST /api/v1/clients` creates a normalized name.
- `POST /api/v1/clients/{client_id}/archive` archives an active client and is idempotent for already archived clients.

## Boundaries

- The selected organization is a requested target only. Verified identity, active membership, role permission and RLS are checked server-side.
- The UI derives create/archive visibility from the verified organization's role, but this is presentation only; server authorization remains decisive.
- Archived clients remain in the database and are visible through the archived filter. No delete or restore operation is provided.
- These endpoints and the experimental schema remain development-only. Use synthetic records only; no real taxpayer data.
- This is not production readiness: approved production migrations, managed identity provisioning, production database operations, backup/restore, secure file storage, CA-reviewed tax logic and deployment hardening remain separate gates.

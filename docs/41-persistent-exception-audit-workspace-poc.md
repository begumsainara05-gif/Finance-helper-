# Persistent Exception and Audit Workspace (Development POC)

- Status: **development-only authenticated frontend integration**
- Depends on: tenant-authorized exception API, audit history API, persistent reconciliation workflow
- Frontend: the Exceptions section switches to server-backed records only when an authenticated access token and organization selector are present; otherwise the existing clearly labeled demo/preview queue remains available.

## Implemented behavior

- Loads saved exception cases with client display name, invoice match key, source comparison differences and explanation.
- Searches the loaded page by case reference, client, invoice number or supplier GSTIN.
- Loads comments for the selected case and creates bounded comments through the authenticated API.
- Updates the case lifecycle among open, in review, resolved and dismissed.
- Loads the organization's append-only audit events for exception cases and refreshes the event list after writes.
- Supports bounded 50-case pagination using the API's offset.
- Sends bearer and organization headers through the shared API client; the server independently validates identity, active membership, permission and tenant RLS context for every request.
- Exposes assignment through an owner/admin-only active member picker. The backend validates the target's current active membership again when saving.

## Important constraints

- The current account schema stores internal user IDs and membership roles, but no member display names or email addresses. The owner/admin picker therefore shows role plus a shortened internal ID; it does not invent profile data or expose provider subjects. The backend rechecks active membership when saving.
- Exception queue details are enriched by joining the exception's stored reconciliation result key to the persisted match result. Cases without a corresponding match detail remain visible with a fallback explanation.
- Audit history is read-only in the frontend. It does not allow editing or deleting audit events.
- The APIs remain disabled outside explicit `FINANCE_HELPER_ENV=development`; the schema is experimental and synthetic-only.
- The frontend integration does not make the product production-ready. Production authentication/account provisioning, member discovery, approved production migrations/database, secure file quarantine/storage, backups/restore, native GST format mapping, CA-reviewed tax rules and deployment are still outstanding.

## Validation

The frontend test suite exercises synthetic exception loading, comments, status transitions and audit refresh. Full CI is required on the draft PR before this integration can be considered validated. No production data, deployment or merge is included.

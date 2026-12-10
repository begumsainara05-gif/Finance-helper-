# Tenant-Scoped Audit History API (Development POC)

- Status: **development-only read API against the synthetic PostgreSQL POC**
- Route: `GET /api/v1/audit-events`
- Permission: `audit.read` (owner/admin only in the POC role catalog)

The endpoint returns the authorized organization's append-only audit events, newest first, with bounded pagination. Optional filters support event type and a fixed entity-type allowlist. The organization is derived from the same verified-identity, membership and RLS transaction as every other protected endpoint; callers cannot supply an organization ID in query parameters.

Audit rows are immutable at the database layer through the 013 POC trigger. The endpoint is read-only and never exposes other tenants' events. CI uses synthetic event records and verifies owner access, viewer denial, and filter validation.

This is not a production audit/compliance certification. The route returns 503 outside explicit `FINANCE_HELPER_ENV=development` and reads only the experimental `finance_helper_poc` schema. No production DB, provider, retention policy execution, tamper-evident external archive, or production deployment exists.

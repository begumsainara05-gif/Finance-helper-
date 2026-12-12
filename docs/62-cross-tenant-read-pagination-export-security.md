# Cross-Tenant Read, Pagination and Export Security Coverage

- Review date: 2026-12-12
- Branch: `test/cross-tenant-resource-api-authorization`
- Data policy: synthetic PostgreSQL fixtures and fabricated identities only
- Status: automated regression coverage added; full CI must pass on the exact branch head
- Review dependency: this draft change is stacked on the reconciliation idempotency work in draft PR #53; keep both unmerged until their complete review and release gates are satisfied
- CI trigger: the stacked base uses the repository's supported `test/**` pull-request target pattern

## API coverage added in this change

| Resource | Cross-tenant attempt | Expected result |
|---|---|---|
| Clients | List a foreign client's UUID and archive it by ID | Foreign client absent; archive returns 404 |
| Audit | Filter for a synthetic event owned by another organization; request a later page | Foreign event absent from results |
| Imports | List a foreign import, request a later page, and read its known UUID | Foreign job absent; detail returns 404 |
| Reconciliation | List a foreign run, request a later page, and read its known UUID | Foreign run absent; detail returns 404 |
| Exception cases | Read comments/assignment history and attempt comment, assignment and status writes by foreign case UUID | Foreign case hidden with 404; no foreign side effects |

The integration tests also retain existing checks for tenant membership selection, role permissions, source-row isolation, idempotency and RLS-backed transaction context. A new regression proves that revoking an active membership blocks the next client API authorization transaction. Route-inventory tests verify that every protected business operation uses the same fail-closed tenant dependency implementation and has exactly one fixed server-side permission; this makes the membership gate common to all inventoried routes.

## CSV export boundary

The current workpaper CSV export is a frontend operation, not a separate backend export endpoint. It assembles the CSV only from saved reconciliation-run detail pages fetched through the authenticated API client. Each API request carries the current access token and selected organization header. The backend run-detail operation must therefore continue to enforce organization membership and row-level security for every page. The existing UI also invalidates in-flight detail/export work when the organization session changes.

No new export endpoint or cross-tenant export capability is introduced by this change. Frontend browser tests should continue to verify session-switch isolation and that exports request only the selected run's paginated details.

## Remaining gaps

- Independent negative route tests for every API operation and every role/permission combination.
- Endpoint-specific membership-revocation response tests for each protected route remain useful additional coverage; current runtime revocation test exercises the shared dependency through the client API.
- Negative tests for all filters, counts, pagination boundaries, exports and background tasks.
- Independent security review of PostgreSQL roles, grants, RLS policies, migrations and privileged database access.
- Browser-level export cancellation and tenant-switch coverage for all supported export sizes.

## Release status

Passing these tests is evidence for the exercised synthetic paths only. It is not a penetration test or production approval. Keep Finance Helper development-only, do not accept taxpayer data, and do not merge or deploy without explicit release approval.

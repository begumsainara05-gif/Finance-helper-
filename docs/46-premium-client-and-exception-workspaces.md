# Premium Client and Exception Workspaces

- Status: **development-only synthetic-data integration**
- Applies to: authenticated, selected organization workspaces.

## Client workspace experience

- Server-backed search, status filtering and pagination remain the source of truth.
- The summary count reflects the current server-filtered query, not an inferred cross-status total.
- Creation remains limited to the existing server-side `clients.manage` permission.
- Archival uses a deliberate two-step confirmation to reduce accidental changes.
- Loading, empty, error and retry states are explicit; switching organizations clears the prior client list before the next response is applied.

## Exception queue experience

- Status chips filter the currently loaded cases and show counts for that loaded set only.
- Search and status filters can be cleared independently or together.
- Queue loading is independent from audit-history loading; a denied audit endpoint no longer hides an otherwise authorized exception queue.
- Refresh and retry affordances are available for queue and audit errors.
- Request sequencing prevents older organization responses from overwriting newer workspace state.
- Comments, status changes and assignments continue to use the existing tenant-authorized APIs and append-only audit trail.

## Boundaries

- No new backend permissions, role assumptions, tax conclusions, or automated case decisions were introduced.
- Counts are explicitly scoped to loaded/server-filtered records; they are not presented as global totals.
- APIs remain development-only. Use synthetic records only.
- Production identity, database provisioning, file quarantine/storage, native GST format support, CA-reviewed reconciliation rules, backups/restore and deployment hardening remain release gates.

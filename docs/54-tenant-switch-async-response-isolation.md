# Tenant Switch Async Response Isolation

- Status: **implemented in development frontend with synthetic regression tests**
- Scope: prevent responses started under one organization from changing visible state after the user switches to another organization.

## Protected workflows

- Saved report detail pagination uses a request generation tied to the selected run and current organization.
- Saved report CSV export checks that the organization and selected run remain current between page batches before generating a download.
- Exception status, comment and assignment mutations ignore stale responses after a workspace switch.
- Switching the exception workspace clears transient form and saving state.
- The team directory clears the previous organization's members immediately while the next directory request is loading.
- Existing list-loading effects discard responses after cleanup/unmount.

## Security boundary

These are frontend consistency and data-separation safeguards. Server-side authorization, tenant-scoped queries and database RLS remain mandatory. A stale browser response guard does not replace backend tenant isolation.

## Regression coverage

Synthetic tests exercise an old report detail response and an old exception comment response arriving after a switch to a different organization, plus the team directory's old-member clearing behavior.

# Client and Reconciliation Tenant-Switch Guards

- Status: **implemented in development frontend with synthetic regression coverage**
- Scope: prevent in-flight client mutations and persistent reconciliation responses from updating a different selected organization.

## Client workspace

- Client create/archive operations capture the current organization generation.
- Responses, errors and loading cleanup from an earlier organization are ignored after a switch.
- A switch resets pending form state, transient messages and local saving state.
- Existing list requests retain their unmount/parameter-change cancellation guard.

## Reconciliation workspace

- A new organization increments the active session generation and clears persisted results, import/run history, previews and transient messages.
- Persistent import/reconciliation operations capture the selected session and client.
- Responses are checked after every asynchronous stage before they can update the visible result, history or parent exception view.
- Stale failures do not overwrite the new organization's error state.
- Requests already accepted by the server are not retroactively cancelled; server authorization and idempotency remain responsible for their durable effects.

## Regression coverage

Synthetic tests delay a client-creation response and a persistent reconciliation run, switch organizations, then resolve the old response and verify that it does not appear in the new workspace.

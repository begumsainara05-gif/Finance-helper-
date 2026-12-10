# Persistent Organization Team Directory

- Status: **implemented as a read-only authenticated frontend view**
- Data source: the existing organization member directory API
- Visibility: only organization owners and administrators are shown the directory view; the backend remains the authoritative enforcement point.

## Behavior

- The Team section loads members using the current in-memory access token and selected organization ID.
- Changing the token, organization or viewer permission reloads the directory.
- In-flight responses are ignored after the component unmounts or its inputs change.
- A manual refresh reloads the current directory.
- Non-owner/admin roles receive a clear restricted-access state without calling the member directory endpoint.
- API errors are shown without substituting local sample identities.

## Scope limits

This is read-only. It does not invite members, change roles, activate/deactivate memberships or assign persistent exception owners. The UI does not treat client-side role checks as authorization; the server must enforce access on every request.

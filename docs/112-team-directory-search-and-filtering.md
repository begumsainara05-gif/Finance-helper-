# Team Directory Search and Filtering — UI Contract

**Status:** merged to `main` in PR #133 at `333ec52929abede6b33f9a1ba8ae1875cefdfb30`; exact-head CI passed all four jobs (run [49526160245](https://github.com/begumsainara05-gif/Finance-helper-/actions/runs/49526160245)). Manual Android/TalkBack review remains outstanding.
**Scope:** read-only presentation over the existing authenticated organization-member endpoint. No invitation, role mutation, membership activation/deactivation, or new backend route is introduced.

## Assumptions

- The server remains the authorization boundary; only owner/admin sessions can fetch the directory.
- The endpoint returns `{ items: [{ user_id, role, label }] }` and roles are exactly owner, admin, reviewer, preparer, or viewer.
- The directory is fetched as one response; this change does not add server pagination.
- Search is a local convenience filter, not an authorization or data-access filter.
- The current development-only backend guard remains unchanged.

## Behavior and exact edge cases

- Search trims leading/trailing whitespace and performs case-insensitive substring matching against label, role and user ID.
- An empty or whitespace-only search matches all members.
- Role filtering is exact and case-sensitive against the five API role values; All roles disables the role predicate.
- Search and role predicates are ANDed.
- A valid empty API list shows the distinct no-members state.
- A non-empty list with zero filtered results shows the no-match state and count `0 of N`.
- API errors clear member data and show an error plus retry action; no sample identity fallback is allowed.
- Retry reissues the same authenticated request.
- Changing token, organization, permission or refresh key invalidates the previous effect; late responses from an obsolete effect are ignored.
- A malformed response (missing/non-array items, empty/non-string user ID, non-string label, or unknown role) is rejected rather than rendered.
- A non-owner/admin view does not call the directory endpoint.
- Refresh is disabled while a request is in progress.

## Complexity

Let N be the number of members returned and L the average searchable text length per member.

- Filtering time: O(N × L) per search/role change; role comparison is O(1).
- Additional filtered-result storage: O(N) worst case.
- No sorting, network request, or database mutation occurs on each keystroke.
- The current API returns the complete directory; very large organizations would need server-side pagination/search before this component is suitable for unbounded N.

## Failure modes and recovery

| Failure | UI behavior | Required boundary |
|---|---|---|
| 401 | API client dispatches session-invalid event; error shown if request remains active | Auth provider handles session invalidation |
| 403 | Show server authorization message; no fallback data | Server membership/role check remains authoritative |
| 503/network failure | Show error and Try again | No automatic retry storm |
| Malformed JSON/shape | API client returns an object; component rejects invalid items | Never render unknown role or malformed identity |
| Organization changes mid-request | Ignore obsolete response and clear old members | No cross-organization stale display |
| Empty directory | Show no-members state | Not conflated with filter no-match |
| Search has no hits | Show zero-of-total count and no-match text | Does not alter server data |
| Unknown role value | Reject the response | Do not silently map unknown roles to a permission |

## Verification required

- Unit tests cover API load, restricted role, organization switch race, API error, case-insensitive ID search, role filtering/no-match and retry.
- Exact-head GitHub Actions run [49526160245](https://github.com/begumsainara05-gif/Finance-helper-/actions/runs/49526160245) passed frontend TypeScript/build, backend tests, PostgreSQL integration and full-history secret scan.
- Manual Android/browser and assistive-technology review remains outstanding; automated CI does not close it.
- Manual mobile and assistive-technology review remains separate and is not inferred from automated tests.
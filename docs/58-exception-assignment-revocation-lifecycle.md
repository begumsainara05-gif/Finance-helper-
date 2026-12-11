# Exception Assignment Revocation Lifecycle

- Status: **implemented in the development POC**
- Data: synthetic records only
- Authorization: fixed server-side `exceptions.review` permission
- History route: `GET /api/v1/exceptions/{case_id}/assignments` (`exceptions.read`)
- Revocation route: `POST /api/v1/exceptions/{case_id}/assignments/{assignment_id}/revoke` (`exceptions.review`)

## Behavior

- Lists assignment history in stable, paginated order with a total count, including active and revoked records. The query is scoped to the authorized exception case and tenant transaction. The frontend loads the first page and exposes a Load older assignments control while more records remain; loaded pages are retained and deduplicated by assignment ID.

- Requires the caller to have active membership and the exception-review permission in the requested organization.
- Confirms the exception case is visible within the authorized tenant transaction.
- Revokes only an active assignment matching both the requested assignment ID and exception case ID.
- Sets `status = 'revoked'` and `revoked_at = now()`.
- Writes an append-only `exception.assignment_revoked` audit event in the same transaction.
- Repeated revocation returns the already-revoked assignment without generating another audit event.
- An assignment belonging to another case or unavailable in the tenant returns a generic 404.

## Regression coverage

`tests/test_exception_assignment_api.py` checks the scoped update predicate, audit event, idempotent replay, non-disclosure of an assignment from another case, paginated history, route permissions and development-only guards. Frontend tests verify that loading the next page preserves the first page. The route authorization inventory asserts that the new endpoint remains protected by the fixed `exceptions.review` permission.

## Limitations

This does not provide membership administration, assignment notifications, due dates, workload balancing, or production authorization approval. Production use remains blocked on the full security, identity, database, storage, privacy and operational release gates.

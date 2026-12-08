# Product Requirements Document

## Users
- Practice owner/admin: organization, clients, team and settings.
- Reviewer/manager: review runs, assign work and approve case closure.
- Preparer/accountant: import files and resolve assigned cases.
- Client viewer: restricted read-only access to approved client information.

## Core journeys
1. Create organization and client workspace.
2. Select client and tax period; upload supported GSTR-2B and purchase-register files.
3. Validate schema, duplicates and row errors; preview before committing import.
4. Run deterministic reconciliation using a versioned ruleset.
5. Inspect field-level match explanations and source lineage.
6. Assign exceptions, comment, change status and record review.
7. Export a report tied to client, period, run ID and rules version.

## Functional requirements
- Server-side organization/client authorization on every request.
- Preserve original source values separately from normalized values.
- Imports are idempotent and have visible processing states.
- Reconciliation runs are immutable snapshots.
- Every result links to source records and explains its category.
- Exception changes and exports create audit events.
- Exports respect the caller's client-level permissions.

## Non-functional requirements
Encryption in transit and at rest; tenant isolation; accessible UI; asynchronous processing; safe retries; backup/restore; redacted logs; monitoring; documented retention.

## Acceptance
A CA-reviewed test corpus must validate matching behavior. Invalid files must produce actionable errors. Cross-tenant access tests, export authorization tests, backup restoration and security review must pass before real customer data is accepted.

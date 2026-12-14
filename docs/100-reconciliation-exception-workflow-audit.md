# Reconciliation-to-exception workflow audit

- Audit date: 2026-12-14
- Audited commit: `dfbc258e4e39caa810c82cbc83c0baf2cc0f0f46`
- Follow-up hardening branch: `audit/reconciliation-exception-tenant-guards`
- Data used: synthetic test fixtures only
- Overall status: **development POC; not approved for real taxpayer data or production**

## 1. End-to-end path traced

1. A tenant-authorized user uploads a standard CSV through `POST /api/v1/imports`, or submits it to the private quarantine intake path when that development environment has the S3 adapter configured.
2. Import validation applies the 4 MiB request limit, parses the documented standard CSV schema, records a SHA-256 fingerprint and parser version, and stores normalized source rows plus an import-history record in the tenant transaction.
3. Import idempotency is serialized with an organization/key advisory transaction lock. Reusing a key with different client/source/content is rejected with 409; an identical retry returns the original import result.
4. A reconciliation request must reference two distinct, completed imports in the same organization and selected client, with the expected source types.
5. The reconciliation engine produces deterministic classifications. Results retain source-row numbers and source-record IDs. The ruleset version is stored with the run.
6. Each non-exact classification creates an open exception case in the same authorized database transaction as the run results.
7. The exception workspace can list/search/filter cases. Reviewers with the required permission can add comments, assign an active organization member, and change status. These mutations append audit events.
8. Reconciliation history and detail endpoints expose run status, category counts, results and source lineage. The run summary explicitly sets `tax_determination: false`.

## 2. Existing automated evidence found

The repository already includes synthetic tests for:
- Import validation, empty and oversized payloads, schema errors and upload boundary behavior.
- Import idempotent replay and conflicting reuse.
- Persistent reconciliation result persistence, exception creation, replay, cross-client rejection, and concurrent first requests.
- Reconciliation engine duplicate/ambiguous matching, deterministic ordering, exact decimal arithmetic, missing/unexpected fields and malformed values.
- Exception listing, comments, assignment, duplicate active-assignment conflict, status changes, audit events, role permissions and cross-tenant resource-ID denial.
- Frontend reconciliation and persistent exception workspace component behavior.
- CI's backend, PostgreSQL tenant integration, TypeScript/build, frontend interaction and real-browser smoke suites.

These tests provide meaningful development evidence. They do not prove the production runtime, provider integrations, legal correctness, or behavior on every physical device.

## 3. Additional tenant-boundary hardening in this audit

Two SQL writes/joins were tightened:
- Exception queue joins now explicitly require the joined client and match-result rows to have the same `organization_id` as the exception case. This is defense in depth in addition to UUID relationships and database tenant controls.
- Reconciliation completion now scopes the final run update by both run ID and organization ID.

The changes are intentionally narrow and do not alter classification rules or tax behavior.

## 4. Remaining workflow acceptance tests / release blockers

| Area | Current evidence | Required before release |
|---|---|---|
| Import → run → exception atomicity | Integration path persists all three in one authorized transaction | Exercise rollback at each write boundary and verify no partial run/cases/audit rows survive |
| Very large logical workloads | Request bounded to 4 MiB; rows bounded by parser | Prove worst-case row-count, database statement time, response pagination and memory bounds |
| Repeated imports and runs | Idempotency and concurrent-first-request tests exist | Load-test multiple workers/processes and confirm lock behavior under production pooler settings |
| Exception lifecycle | Read/comment/assign/status/revocation and audit code/tests exist | Confirm legal status transitions, reviewer reassignment policy, comment retention and audit immutability with product/security reviewers |
| Source lineage | Source-row IDs and match details are persisted | Verify export and UI preserve lineage across every page and after client archive |
| Frontend workflow | Component tests and browser smoke tests exist | Human-run full flow on supported Android browsers and screen sizes |
| GST/domain semantics | CA workbook exists; rules are deterministic | Practicing CA must approve source schemas, normalization, credit/debit notes, amendments, periods and wording |
| Production authorization | Routes deliberately reject non-development mode | Do not remove this gate until production identity, database, RLS, rate-limit, revocation and storage paths are provisioned and independently tested |

## 5. Important architectural boundary

Import and reconciliation persistence currently execute synchronously inside the authorized request transaction. The run's `queued` and `processing` states are set and completed within that same transaction; they are not evidence of a deployed asynchronous run worker. A crash rolls back the transaction rather than leaving a durable resumable run. If processing is moved to workers later, use a transactional outbox/queue, leases, idempotent worker transitions, bounded retries and dead-letter review; do not simply split the current transaction.

The scanner/clean-file intake workers documented elsewhere are a separate pipeline. A clean scan is not a completed import or reconciliation.

## 6. Privacy/legal preparation status

The privacy inventory and notice/terms worksheet remain internal drafts. They correctly leave operator identity, actual subprocessors/regions, retention periods, rights handling, incident timelines and final terms for the product owner and qualified Indian counsel to verify. No customer-facing notice is approved by this engineering audit.

Required human sign-offs:
- Product owner: actual data inventory, purposes, user eligibility, retention and support contact.
- Qualified Indian privacy counsel: applicable law and rules as of launch, notice/terms, rights, grievance and incident requirements.
- Security reviewer: deployed controls and residual risks.
- Release owner: exact published version matches shipped behavior.

Do not invent legal entity details, contact addresses, provider locations, fees, warranties or compliance claims.

## 7. Production infrastructure preparation status

Existing provider-neutral plans cover TLS, exact CORS origins, managed identity, isolated environments, PostgreSQL/RLS, private versioned object storage, separate least-privilege workers, secrets/KMS, monitoring, immutable artifacts and restore drills.

No cloud resources are provisioned or verified. Still required:
- An authorized adult/business owner approves provider, region, budget ceiling and service ownership.
- Separate development/staging/production accounts and resources.
- Managed database, queue, private object storage, identity provider, key management and runtime secret manager.
- Network boundaries, workload identities, WAF/ingress, TLS, rate limits and tested tenant RLS under the exact runtime role.
- Backup/PITR configuration and a measured isolated restore drill with approved RPO/RTO.
- Monitoring, alert routing, on-call owner, incident playbooks, cost controls and rollback rehearsal.
- Independent security, privacy/legal and CA reviews before any production data.

No provider was selected and no paid resource or credential was created. Keep the application synthetic-data-only and development-gated.

## 8. Release decision

**Not approved for production.** The engineering path is materially covered by automated synthetic tests, and this audit adds explicit tenant predicates. The remaining gates are not paperwork-only: asynchronous durability/load behavior, deployed infrastructure, human device testing, CA rules approval, legal approval and independent security validation must be evidenced before launch.

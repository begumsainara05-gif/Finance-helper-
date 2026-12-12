# Cross-Tenant Exception Resource API Regression Tests

- Status: implemented as synthetic PostgreSQL integration coverage
- Branch: `test/cross-tenant-resource-api-authorization`
- Data policy: fabricated organizations, identities, clients, runs and exception cases only

## Coverage added

The exception API integration suite now seeds two independent organizations and verifies that an active reviewer in the first organization cannot use a known UUID belonging to the second organization to:

- Discover the foreign case through a client-filtered exception queue.
- Read foreign case comments or assignment history.
- Add a comment or create an assignment on the foreign case.
- Change the foreign case status.

The test expects tenant-hidden resources to behave as not found (404), and independently checks that the foreign case remains unchanged and no comment, assignment or audit event is created for the requesting tenant.

## Security intent

This is an object-level authorization / insecure direct object reference regression test. It complements, but does not replace:

- The role/permission matrix integration test.
- The route-to-permission inventory test.
- PostgreSQL RLS and transaction-local tenant-context integration tests.
- Cross-tenant tests for client, import, reconciliation, audit, pagination, exports, background work and membership revocation.

## Validation

Run the full backend, PostgreSQL 16 integration, frontend, browser smoke and full-history secret scanning workflows on the exact branch head. A passing test suite is evidence for the covered cases only; it is not an independent security review or production approval.

Finance Helper remains a development-only POC. Keep synthetic fixtures only; do not onboard customers or accept taxpayer data.

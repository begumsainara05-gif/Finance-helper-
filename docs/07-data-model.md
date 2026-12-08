# Data Model and Tenancy

## Core entities
Organization, User, Membership, Client, TaxPeriod, SourceFile, ImportJob, SourceRecord, CanonicalInvoice, ReconciliationRun, MatchResult, ExceptionCase, CaseComment, Assignment, AuditEvent and ExportArtifact.

## Data principles
- Every tenant-owned record has organization scope.
- Client-owned records also have client scope.
- Enforce authorization server-side; never trust browser-supplied tenant IDs.
- Preserve raw source values and normalized values separately.
- Every match links to its source records, run and rules version.
- Reconciliation runs are immutable.
- Keep stable IDs; display names are not identifiers.

## Invoice fields (subject to CA/schema review)
Supplier and recipient GSTIN, document type/number/date, tax period, taxable value, tax components, source reference, raw values and normalization warnings.

## Isolation tests
Attempt cross-tenant access through guessed IDs, altered requests, background jobs, search, reports and exports.

## Lifecycle
Define retention by data category, temporary-file expiry, export and deletion workflows, backup expiry and lawful hold procedures. Use versioned migrations; test migration and recovery before production.

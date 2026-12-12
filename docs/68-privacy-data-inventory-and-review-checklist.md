# Privacy Data Inventory and Review Checklist

Status: engineering inventory template; not legal advice or a compliance determination.
Qualified Indian privacy counsel must assess applicable law, rules, commencement, notifications and contractual duties as of intended launch.
Data mode: synthetic data only until review and release approval.

## Data inventory to complete against the deployed architecture

| Data category | Current/possible source | Purpose | Controls to verify |
|---|---|---|---|
| Provider identity (issuer, subject) | OIDC access token | Resolve verified identity | Minimize, restrict access, never log token |
| Internal user and organization membership | POC database | Authorization | Tenant isolation, audit, correction/deletion workflow |
| GSTIN, legal name, invoice and tax values | Uploaded CSV/customer systems | Reconciliation | High sensitivity, encryption, tenant isolation, no log/analytics leakage |
| Uploaded file bytes | Future private object storage | Quarantine and scanning | Private bucket, immutable version, malware scan, retention/deletion |
| Normalized import rows | POC PostgreSQL | Preview/reconciliation | Tenant isolation, retention, export/deletion |
| Security/audit events | API and worker actions | Security/accountability | Minimize payload, restrict access, tamper resistance, retention |
| Operational telemetry | Application/hosting | Reliability | No taxpayer content, tokens or unjustified direct identifiers |

This is a starting inventory, not a claim every listed activity currently exists. Update it against actual data flows, providers, subprocessors and frontend behavior before launch.

## Questions counsel and product owner must resolve
- Who determines processing purposes and means, and which parties act as processors/sub-processors?
- What lawful basis, notices, consent or other disclosures apply to each purpose?
- What data is necessary, and what must never be collected?
- What retention periods apply to originals, normalized rows, audit trails, backups and support records?
- How are access, correction, erasure, grievance and other applicable rights requests received and fulfilled?
- What statutory or contractual retention exceptions apply, and how are legal holds handled?
- What breach assessment, escalation, recordkeeping and notification timelines apply?
- Which hosting, storage, email, analytics, monitoring and support vendors receive data, and where?
- What cross-border transfer, localization, security and contractual requirements apply?
- What notices and agreements are required for business customers, their staff and uploaded third-party invoice data?

## Engineering controls to verify
- data-flow diagram covers browser, API, database, object storage, queue, scanner, logs, backups and support tooling
- no taxpayer data in URLs, analytics, crash reports, client-side error trackers or application logs
- encryption in transit/at rest; key access and rotation documented
- least-privilege access and tenant isolation independently tested
- export, correction and deletion tested end-to-end, including derived rows, object versions and backup expiry
- retention enforced automatically and audited; no indefinite default
- support access approved, time-limited, logged and reviewed
- incident response and vendor/subprocessor inventory maintained
- privacy notice is clear, accurate and consistent with actual product behavior

## Sign-off record
Counsel must record materials reviewed, effective dates, applicability analysis, required product changes and unresolved issues. Product owner signs the data inventory and retention schedule. Security reviewer verifies implemented controls. Do not label the service compliant based only on this checklist.

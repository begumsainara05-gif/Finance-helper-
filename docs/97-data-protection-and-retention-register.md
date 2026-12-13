# Data Protection, Privacy and Retention Register

- Status: **ENGINEERING DRAFT — LEGAL/PRIVACY REVIEW REQUIRED**
- Data boundary: synthetic development only
- Owner: product/business operator to be appointed before production
- Review date: before any production collection and whenever purposes, processors or applicable law change

This register is an engineering inventory, not a privacy notice, legal opinion or compliance certification. Qualified counsel/privacy reviewer must confirm current applicable Indian and other relevant laws, commencement/transition provisions, contracts and processor terms before any real data is collected.

## 1. Data inventory and minimization

| Data class | Current prototype handling | Proposed purpose if approved | Minimization/control | Retention decision |
|---|---|---|---|---|
| Login identity (OIDC issuer + subject) | Synthetic identity fixtures; OIDC foundation | Authenticate an account and map membership | Do not auto-link by email; never log bearer tokens | UNDECIDED — counsel/operator |
| Email/name/profile | Not required by current tenant API; provider may return profile claims | Account contact only if product requires it | Collect only necessary attributes; avoid copying full provider profile | UNDECIDED |
| Organization/client labels | Synthetic names in CI/demo | Organize authorized workspaces | No GSTIN or taxpayer identity needed for the initial demo | UNDECIDED |
| GSTIN and taxpayer identifiers | Demo fixtures only | Identify source records if approved | Mask in UI/logs/exports where possible; restrict access | UNDECIDED |
| Source files and parsed rows | Synthetic CSV only; development persistence POC | Import and compare authorized records | Private quarantine, bounded parsing, malware scanning, least privilege | UNDECIDED |
| Reconciliation results and exception notes | Synthetic PostgreSQL POC | Explain differences and review work | Store only necessary lineage and decisions; tenant scope every record | UNDECIDED |
| Audit/security events | Synthetic events | Accountability and incident investigation | No credentials or unnecessary personal data; append-only access | UNDECIDED |
| Network/security metadata | Runtime security controls | Abuse prevention and security operations | Avoid raw IP persistence; use keyed pseudonymous fingerprint if justified | UNDECIDED |
| Support requests | No production support channel established | Resolve user issues | Warn users not to send taxpayer files or credentials | UNDECIDED |
| Backups and logs | No production backup/recovery service approved | Restore and incident response | Same or stronger access/encryption/retention controls as source data | UNDECIDED |

## 2. Purpose and access register

For every production data field, document:

- Exact purpose and whether it is necessary for that purpose.
- Data subject / organization role and controller/fiduciary / processor allocation as confirmed by counsel.
- Collection source and user-facing notice at collection.
- Applicable lawful basis/consent requirement as confirmed by counsel.
- Recipients, subprocessors, hosting regions, support access and cross-border flows.
- Role-based access and audit event required.
- User rights/request workflow and response owner.
- Deletion, legal hold, backup expiry and exception handling.

Do not collect real data while any required purpose, role, notice or processor term remains unresolved.

## 3. Retention schedule — intentionally unresolved

No universal retention duration is assigned here. The product owner and qualified counsel must set durations by data class, purpose, applicable statutory/accounting obligations, contractual commitments and legal-hold needs.

| Data class | Proposed trigger | Retention duration | Deletion method | Evidence |
|---|---|---|---|---|
| Original uploaded source object | Import completion / account closure / request | TO BE APPROVED | Delete exact object version and verify absence; retain only approved evidence | Object-version deletion receipt |
| Parsed normalized source rows | Purpose completed / account closure / request | TO BE APPROVED | Tenant-scoped deletion or approved anonymization | Row counts + transaction/audit record |
| Reconciliation workpapers | Contractual/statutory purpose ends | TO BE APPROVED | Controlled deletion with legal-hold check | Deletion job report |
| Exception comments and assignments | Case/account lifecycle event | TO BE APPROVED | Policy-driven deletion with audit controls | Deletion job report |
| Security/audit events | Security/legal retention trigger | TO BE APPROVED | Restricted archival then controlled expiry | Retention job report |
| Backups | Backup expiry schedule | TO BE APPROVED | Provider lifecycle expiry; document residual copies | Backup inventory and expiry evidence |
| Support tickets | Ticket closure / legal requirement | TO BE APPROVED | Controlled ticket-system deletion | Ticket-system audit |

## 4. Data-subject and customer request workflow

Before production, implement and test a request register with:
1. Receive and authenticate the request without collecting unnecessary identity documents.
2. Identify relevant account/organization and determine requester authority.
3. Route to a trained owner and counsel where required.
4. Locate relevant production records, exports, logs, processors and backups.
5. Check statutory retention and legal holds.
6. Approve access/correction/deletion/withdrawal or document the lawful reason for refusal.
7. Execute and verify actions across database, object storage, search/cache, support systems and downstream processors.
8. Communicate outcome within the applicable timeframe.
9. Retain only the minimum evidence required to demonstrate completion.

No deletion may bypass legal hold, tenant isolation or immutable audit requirements. Do not promise immediate deletion from immutable backups; document the approved expiry process.

## 5. Security and processor controls

- Backend-only secrets; no privileged credentials in Vite/browser bundles or Git.
- TLS in transit; managed encryption at rest; separate key ownership and rotation.
- Private object storage with versioning, public-access blocks and KMS controls.
- Malware scanning before parsing/reconciliation.
- Least-privilege service identities; separate API, resolver, scanner, worker and operator roles.
- Tenant authorization on every API, export, signed URL and background job.
- Redacted structured logs; never log passwords, tokens, DSNs, full file contents or unnecessary GSTINs.
- Processor/subprocessor inventory, DPAs, region/data-flow review and support-access controls.

## 6. Privacy review sign-off

- Counsel/privacy reviewer:
- Applicable law and current rules checked on:
- Product purposes and lawful basis approved:
- Notice/consent wording approved:
- Controller/processor roles approved:
- Processor/DPA and cross-border review complete:
- Retention schedule approved:
- Rights request and breach process tested:
- Approval evidence URL:
- Next review date:

Until this register is completed and independently approved, production collection of personal, financial or taxpayer data is prohibited.

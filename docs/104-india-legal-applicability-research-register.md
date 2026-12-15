# India Legal Applicability Research Register (Preliminary)

**Research snapshot:** 14 December 2026  
**Status:** Research aid only — not legal advice, legal approval, or a compliance certification.  
**Product boundary:** Finance Helper v0.1 is a synthetic-data development prototype. It must not accept real taxpayer, invoice, banking, or confidential customer records.

## 1. Executive position

Do not publish this register as a privacy notice or terms of service. It records primary-source legal materials and the questions a qualified Indian lawyer must resolve against the actual operator, customer model, data flows, hosting, and commercial plans.

The project is not ready to onboard customers or process real financial records. A legal document cannot be finalized until the legal operator/controller identity, actual processing inventory, recipients/processors, locations, retention rules, support/grievance route, and rights-handling process are verified.

## 2. Digital Personal Data Protection Act, 2023 and Rules, 2025

Primary materials:

- Digital Personal Data Protection Act, 2023: https://www.meity.gov.in/static/uploads/2023/08/DPDP-Act-2023.pdf
- Digital Personal Data Protection Rules, 2025, G.S.R. 846(E), 13 November 2025: https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf
- Commencement notification, G.S.R. 843(E), 13 November 2025: https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf
- PIB explanation of the notified Rules (14 November 2025): https://www.pib.gov.in/PressReleasePage.aspx?PRID=2190014

### Phased commencement (verify amendments/notifications before each release)

The commencement notification phases provisions rather than making every substantive duty effective on publication:

| Date | Broad commencement group |
|---|---|
| 13 November 2025 | Institutional, definitional, rule-making and specified miscellaneous provisions listed in G.S.R. 843(E); Rules 1, 2 and 17–21 |
| 13 November 2026 | DPDP Act section 6(9), section 27(1)(d), and Rule 4 |
| 13 May 2027 | The remaining principal data-fiduciary duties and data-principal rights listed in G.S.R. 843(E), and Rules 3, 5–16, 22 and 23 |

This table is a navigation aid, not a substitute for reading the exact commencement notification, the Act as amended, the Rules and later corrigenda/orders. In particular, counsel must check the October 2026 Removal of Difficulties Order and any subsequent Gazette instruments before approving a launch.

### Questions for counsel and the accountable operator

1. Which person/entity is the Data Fiduciary for each product flow, and is Finance Helper acting as a processor for accounting practices in any flow?
2. Which data is personal data even in the current prototype (for example, account identity, email, user identifiers, team membership, support correspondence, and organization contact details)?
3. What notice, purpose, consent or other permitted basis applies to each flow, and what is the effective-date position on the intended launch date?
4. What processes are required for access, correction, erasure, grievance handling, withdrawal, breach response, and records of processing when the relevant provisions commence?
5. Are any users children under the Act's definition, and what age/consent controls would apply? Do not launch child-facing onboarding without specific legal review.
6. Which processors/sub-processors receive data, in which countries/regions, under what contracts and security terms?
7. What retention periods and legal holds apply to each data class, including audit evidence, backups, object versions, logs, exports and derived reconciliation records?
8. What breach-response roles, escalation contacts, timelines and evidence are required for the applicable provisions and contracts?

The product's current synthetic-only restriction does not prove that it holds no personal data: authentication and workspace identity data must be inventoried separately.

## 3. Consumer Protection (E-Commerce) Rules, 2020

Primary source: Government of India Gazette notification G.S.R. 462(E), 23 July 2020: https://consumeraffairs.gov.in/public/upload/files/E%20commerce%20rules_1732703966.pdf

The Rules describe broad coverage of goods and services bought or sold over digital/electronic networks, including digital products, subject to the text and exceptions. Counsel must determine whether the actual Finance Helper business model and operator qualify as an e-commerce entity and which specific duties apply. Do not assume that every SaaS feature or B2B-only workflow is automatically within or outside scope.

Before any paid plan:
- Confirm the contracting legal entity and seller/service-provider identity.
- Review required disclosures, grievance handling, pricing, renewal, cancellation, refund and complaint processes against the actual model.
- Present material terms before purchase and avoid misleading claims or dark patterns.
- Do not collect payment until the commercial terms, fulfilment process and support channel are approved.

## 4. Other legal domains requiring a scoped opinion

This register does not decide applicability. Counsel should assess the product's actual features and commercial model for:

- Information Technology Act, 2000 and rules still applicable during the DPDP transition, including the interaction with section 44(2) of the DPDP Act and the notified commencement schedule.
- Contract Act and enforceability of online terms, authority to upload third-party records, confidentiality and processor/customer obligations.
- Consumer Protection Act, 2019 and applicable rules/guidelines for the actual B2B/B2C offering, advertising and subscription practices.
- GST, invoicing and tax obligations of the operating entity if/when commercial subscriptions begin. The prototype does not file GST returns or provide tax advice.
- Intellectual property and licensing for any tax datasets, forms, logos, sample invoices, third-party libraries and customer-provided material.
- Applicable employment, child-safety and accessibility obligations if the product's audience, workforce or service model makes them relevant.

No conclusion in this section is a finding that a particular statute definitely applies or does not apply.

## 5. Facts that must be supplied and verified (not invented)

| Required fact | Current status | Release treatment |
|---|---|---|
| Legal operator name, entity type, registered address and jurisdiction | Not supplied/verified | Blocker |
| Accountable adult/business owner and authority to operate service | Not confirmed | Blocker |
| Support and grievance email/address/owner, monitored response process | Not supplied/verified | Blocker |
| Actual data inventory and purpose per field | Partial engineering inventory only | Blocker |
| Hosting, database, storage, backup and log regions | No production topology approved | Blocker |
| Complete processor/subprocessor list and contracts | Not established | Blocker |
| Retention schedule and deletion/backup expiry evidence | Not approved; full erasure not implemented | Blocker |
| User/customer type and B2B/B2C classification | Product intent only | Counsel decision |
| Pricing, renewals, cancellations and refunds | No approved paid offer | Blocker before payments |
| Security incident and grievance escalation owners | Not assigned | Blocker |

## 6. Engineering facts verified in repository (not legal conclusions)

- The application describes itself as a synthetic-data development prototype and warns against real taxpayer/client uploads.
- Protected backend operations use verified identity, active organization membership, role/permission checks and tenant-scoped transactions in the PostgreSQL POC.
- Import endpoints impose a 4 MB body limit, strict CSV parsing and idempotency controls.
- CSV export cells are quoted and formula-prefixed values are neutralized; tests cover equals, plus, at-sign, minus, tabs, newlines and leading whitespace.
- The client API supports archive; it does not expose a complete user-facing client/data erasure workflow.
- Migration 020 is a retention outbox/state machine for source-file object deletion evidence. It does not itself erase object bytes, normalized rows, reconciliation results, audit events, exports, logs, caches or backups.
- The project has no approved production hosting topology or deployed retention worker/provider deletion evidence.

These are repository-level observations and must be rechecked against the deployed build before any launch.

## 7. Required legal review deliverables

Before real data or commercial onboarding, obtain a written review from qualified Indian counsel that:

1. Identifies the legal operator and each relevant role (Data Fiduciary/processor, service provider, e-commerce entity, etc.) for the actual model.
2. Maps the laws and provisions effective on the planned launch date, including commencement notifications, amendments, corrigenda and relevant state/sector-specific requirements.
3. Reviews final privacy notice, terms, customer/processor agreement, acceptable-use rules and any consent/notice UX.
4. Approves the retention schedule, deletion exceptions, backup expiry disclosures, grievance channel and rights-request workflow.
5. Reviews subscription disclosures, renewal/cancellation/refund terms and marketing claims before payments.
6. Records assumptions, unresolved risks, responsible owner, reviewer identity/qualification, date and next review trigger.

## 8. Release gate

Until the above facts and review are complete: keep synthetic-only mode; do not accept real taxpayer/client data; do not publish this research register as a legal notice; do not activate payments, production identity providers, live financial/GST integrations, or production deployment.

**Last reviewed:** 14 December 2026. Recheck official Gazette sources and amendments immediately before legal sign-off and each material release.

# Provider Evaluation and Synthetic POC Plan

- Status: **Supabase Mumbai selected provisionally for the synthetic development POC only; production provider remains unselected**
- Evidence checked: 2026-12-09
- Depends on: `17-auth-database-architecture-decision.md`, `19-postgresql-schema-and-tenant-safety-plan.md`
- Safety boundary: fabricated records only; no production accounts, paid resources, credentials or taxpayer data

## 1. Decision summary

Keep PostgreSQL as the data model. Supabase Mumbai (`ap-south-1`) is now the provisional synthetic-development POC target. This is not a production provider selection or approval to process real data. Keep the separate Sydney project untouched until the Mumbai POC is validated.

The strongest current trade-off is:

- **Supabase** is the more integrated option for the current India-first product because its published region list includes Mumbai (`ap-south-1`) and it combines Postgres, Auth and Storage. Its documented RLS model is useful, but it must be tested through the actual FastAPI connection path. The Free plan is a prototype tier, not a recovery-ready production plan.
- **Neon** is an attractive low-cost PostgreSQL development option with database branching, a larger published Free database allowance and a short instant-restore window. Its current published AWS region list includes Singapore but no India region. Its backend now includes Managed Better Auth and Object Storage in selected regions, but compatibility with this FastAPI architecture must be proven rather than assumed.

**No production recommendation is made by this document.** A provider decision requires passing the POC gates below, confirming legal/data-processing requirements with qualified review, and checking live plan terms immediately before selection.

## 2. Current provider comparison

| Area | Supabase | Neon | Finance Helper implication |
|---|---|---|---|
| PostgreSQL | Managed Postgres | Managed serverless Postgres | Both satisfy the relational-model requirement in principle |
| India region | Mumbai `ap-south-1` is listed | Current AWS list includes Singapore, not India | Supabase has a regional advantage if India-only hosting is required; confirm full data-flow commitments |
| Region changes | Project region is fixed; migration to a new project is required | Project region is fixed; migration to a new project is required | Region choice must happen before any real data |
| Auth | Integrated Supabase Auth | Managed Better Auth is now offered | Test token verification, session expiry/revocation and FastAPI integration; do not trust client session claims |
| RLS | Integrated JWT helper functions and documented policy/testing workflow | Standard PostgreSQL RLS is available; identity context must be designed for the chosen auth integration | Test the real DB role and transaction context, not a SQL-console-only demonstration |
| Object storage | Integrated Storage with policy controls | S3-compatible Object Storage is offered; feature availability varies by region | Verify private bucket policies, signed URL expiry, scanning/quarantine and deletion |
| Free database allowance | 500 MB/project | 1 GB/project | Neon offers more published free DB capacity |
| Free activity limits | Free projects pause after 1 week of inactivity; up to 2 active projects | 100 CU-hours/project/month; 10 branches/project; 6-hour instant-restore window | Different operational behavior; measure cold start, idle use and test-branch workflow |
| Free file storage | 1 GB | 5 GB/project for Neon Object Storage | Do not choose based on quota alone; storage security and region availability are release gates |
| Backups/recovery | Free: automatic backups not included; Pro lists daily backups retained 7 days; PITR is a paid add-on | Free includes 6-hour instant restore window | Neither short-window/free-tier feature should be treated as a complete business continuity plan |
| Published entry price | Free; Pro starts at US$25/month before any additional compute/usage costs | Free; paid usage-based plans | Re-check the billing calculator, taxes, compute, storage, egress and recovery costs before any paid action |
| Operational fit | More integrated services; fewer initial vendors | Strong database branching and usage-based database economics; more integration decisions if external services are selected | Keep FastAPI as the sole business API in either design |

### Important interpretation

- A region label is not a legal compliance certification. Supabase states that primary database, Auth, Storage and backups are in the selected region, but some processing categories may occur outside it. Review its current DPA and data-residency FAQ before any data-processing decision.
- The Neon region list is a snapshot checked on 2026-12-09. It currently lists Singapore as its Asia-Pacific region and does not list an India region. Re-check before selection.
- Neon's newer Managed Better Auth and Object Storage are relevant capabilities, but the POC must establish that the selected integration works cleanly with the existing React + FastAPI modular-monolith. Do not move business logic into provider functions just to use a free-tier feature.
- RLS is not a replacement for API authorization. A privileged database role or Supabase secret/service role can bypass RLS. Ordinary tenant requests must not use a bypass role.

## 3. Synthetic POC architecture to test

Use the existing isolated PostgreSQL POC as the shared schema baseline. Create a disposable project only after the account owner explicitly decides to do so. Do not put credentials or connection strings in GitHub.

For each provider candidate, use the same fabricated fixture set:

- Organization A with two synthetic users: owner and staff.
- Organization B with one synthetic owner.
- Two synthetic clients under Organization A and one under Organization B.
- Synthetic import jobs, source rows, reconciliation runs and exception cases.
- One revoked membership and one suspended membership.
- Random, non-personal identifiers and clearly fake invoice values.

The FastAPI service remains the only business/API boundary. The browser never receives a database connection string, privileged API key or service-role credential.

## 4. Mandatory POC test gates

| Gate | Test | Pass condition |
|---|---|---|
| G1 Identity verification | Verify a valid token server-side; reject forged, expired, wrong-issuer and wrong-audience tokens | FastAPI derives actor identity only from verified claims |
| G2 Membership | Test owner, staff, viewer, suspended and revoked memberships | Every protected request checks active membership and permission; revocation takes effect on the next request |
| G3 Tenant isolation | Organization A attempts to read, update, delete, count, search and export Organization B records by changing IDs, filters, sort, pagination and request body | No data disclosure or mutation; non-disclosing denial |
| G4 RLS under real path | Run requests through FastAPI using the intended least-privilege database role, transaction-local identity/tenant context and actual connection pooler mode | Policies deny cross-tenant access on SELECT/INSERT/UPDATE/DELETE; no accidental bypass |
| G5 Pooling safety | Execute concurrent requests for different organizations through the intended pooler | Transaction context never leaks between requests; rollback/error paths clear context |
| G6 Background jobs | Queue a fabricated import under A, then tamper with the organization/client references | Worker reloads and verifies ownership from persisted job data; rejects altered scope |
| G7 Storage | Upload fabricated file, keep it private, test wrong-tenant access and signed URL expiry | No public object access; authorization is checked before issuing short-lived links |
| G8 Quarantine | Test invalid file type, oversized file, parser failure and simulated scan failure | File remains quarantined or rejected; no untrusted file reaches reconciliation |
| G9 Audit | Attempt UPDATE/DELETE of audit events using ordinary application role | Database denies mutation; corrections are appended as new events |
| G10 Restore | Create synthetic records, perform a documented backup/export and restore into a separate disposable project/database | Restored schema, constraints and fixture counts match; recovery time and data-loss window recorded |
| G11 Retention/deletion | Delete a synthetic tenant and inspect primary DB, objects, exports and backup expiry behavior | Documented lifecycle is enforceable; backups are not falsely represented as immediately erased |
| G12 Cost/limits | Simulate expected development and small-pilot usage; inspect quota alerts, compute, storage, egress and restore charges | Cost model has explicit thresholds and no unapproved automatic paid upgrade |

A pass on one provider does not imply the other passes. Save reproducible test scripts and sanitized evidence in the repository.

## 5. Provider-specific checks

### Supabase

1. Select Mumbai only for a disposable synthetic project if the POC is authorized.
2. Enable RLS on every tenant-owned table and define explicit grants and per-operation policies.
3. Test the FastAPI JWT verification mechanism and how the verified subject is safely conveyed to Postgres within each transaction.
4. Prove that the ordinary FastAPI database role cannot bypass RLS; keep secret/service-role keys out of ordinary request paths.
5. Test Storage policies separately; table RLS does not automatically secure object access.
6. Test free-tier inactivity pause and the cost of a production-capable plan with backups and any required PITR.
7. Review the current Data Processing Addendum and all out-of-region processing disclosures.

### Neon

1. Use Singapore for the initial regional comparison only if a disposable synthetic project is authorized; record application-to-database latency from the eventual hosting region.
2. Confirm current Managed Better Auth compatibility with the FastAPI token-verification and revocation design. If a separate identity provider is needed, include its cost and operational burden.
3. Test PostgreSQL RLS using a least-privilege role and transaction-local identity/organization context set only after FastAPI verifies the token.
4. Confirm Object Storage availability in the selected region and test bucket access, signed URL expiry and tenant separation.
5. Test branch lifecycle, branch data isolation and the exact limits of the free instant-restore window.
6. Test scale-to-zero resume latency, connection pooling, concurrent API requests and monthly compute consumption.
7. Confirm whether the lack of a currently listed India region is acceptable for the product's data-location requirements; do not infer legal suitability from latency alone.

## 6. Architecture rules that remain fixed

- FastAPI remains the business/API boundary.
- Browser clients never receive database credentials or privileged provider keys.
- All tenant-owned rows retain explicit organization scope and composite ownership constraints.
- Every request checks server-verified identity and current membership.
- RLS is defense-in-depth; explicit organization filters and API authorization remain mandatory.
- Background workers re-check job ownership and membership before processing.
- Private file storage, quarantine, malware scanning, retention and deletion are required before real uploads.
- No real taxpayer data, customer onboarding or production persistence until provider selection, security review, legal/data-processing review and restore evidence are approved.

## 7. Decision record template

Do not mark a provider selected until the following fields have evidence:

- Provider and exact plan:
- Exact database and storage region:
- Identity provider and token verification method:
- FastAPI connection role and pooling mode:
- RLS policy test results:
- Cross-tenant API test results:
- Membership revocation result:
- Private storage and quarantine result:
- Backup/restore result, measured RPO and RTO:
- Retention/deletion result:
- Monthly cost at expected workload, in USD and INR:
- Quota alerts and spending controls:
- DPA/subprocessor/data-location review:
- Known limitations and rollback/migration plan:
- Reviewer and approval date:

Until this record is complete, provider status remains **not selected**.
 
## 8. Official references checked

- Supabase regions: https://supabase.com/docs/guides/platform/regions
- Supabase RLS: https://supabase.com/docs/guides/database/postgres/row-level-security
- Supabase pricing: https://supabase.com/pricing
- Supabase backups: https://supabase.com/docs/guides/platform/backups
- Supabase data residency FAQ: https://supabase.com/legal/privacy-resources/data-residency-and-transfers-faq
- Neon regions: https://neon.com/docs/introduction/regions
- Neon Free plan update (2026-10-02): https://neon.com/blog/neon-free-plan-1-gb-per-project

Provider terms and capabilities change. Re-verify official documentation, contract terms and the live console immediately before any provider decision.

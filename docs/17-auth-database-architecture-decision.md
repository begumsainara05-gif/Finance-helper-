# ADR-001: Authentication, Database and Tenant-Isolation Direction

- Status: **Provisional direction; provider selection deferred**
- Date: 2026-12-09
- Scope: v0.1 authentication, organization membership, client workspaces, imports, reconciliation records, exceptions, assignments and audit history
- Implementation status: **Not implemented**

## Context
The current application is a React + TypeScript frontend with a FastAPI modular-monolith API. Reconciliation is stateless and development-only. The product needs relational records, organization/client ownership, durable audit events and secure file workflows. The backend remains the source of truth.

A provider must not be selected solely because a free tier exists. Tax and business records require clear ownership, access controls, recovery, retention, region and operational safeguards. Free tiers may be suitable for development but are not automatically suitable for production customer data.

## Requirements that any option must satisfy
1. PostgreSQL-compatible relational integrity for organizations, memberships, clients, periods, source files, imports, source records, canonical invoices, runs, matches, exceptions, assignments and audit events.
2. Server-verified authentication and membership on every protected request.
3. Deny-by-default authorization with organization and client scope enforced in every query and background task.
4. Defense-in-depth database policies; application authorization must remain correct even if a privileged database connection bypasses row-level security.
5. Durable, append-only audit events with server-derived actor and organization identifiers.
6. Private object storage, short-lived download links, file quarantine/scanning and explicit retention/deletion.
7. Tested backups and restoration, region/data-processing review, secret rotation, monitoring and predictable cost controls.
8. Keep FastAPI as the business/API boundary; the browser must not receive database service-role credentials or write directly to protected tables.

## Options reviewed
| Option | Strengths | Risks / trade-offs | Current assessment |
|---|---|---|---|
| Supabase (Postgres + Auth + Storage) | Integrated PostgreSQL, authentication and object storage; documented row-level security support; fast initial integration | Free tier currently lists 500 MB database, 1 GB file storage and projects pausing after one week of inactivity; automatic daily backups are listed on Pro, not Free. Pro is listed from US$25/month. Need to prove FastAPI JWT verification, RLS execution context, storage policies, region and recovery fit | **Strong candidate for a development proof-of-concept; not approved for production data on Free** |
| Neon Postgres + Managed Better Auth / Object Storage or separately selected services | Standard PostgreSQL, database branching, usage-based compute and a current Free allowance of 1 GB DB storage, 100 CU-hours/month and 6-hour instant restore; Managed Better Auth and Object Storage are now available in selected regions | Current published AWS region list includes Singapore but not India; verify FastAPI auth integration, storage region availability, RLS context, restore limits and costs. Free-tier limits are not a production recovery plan | **Strong synthetic POC candidate; India-region constraint and integration fit must be resolved** |
| Firebase Authentication + Cloud Firestore | Convenient authentication and managed document database; Spark has no-cost quotas for many auth options and Firestore | Document-oriented model is less natural for the product's relational constraints, multi-entity reporting and joins; quotas can stop service for the remainder of the month when exceeded on Spark | **Not preferred for the core financial/reconciliation data model** |
| Self-managed PostgreSQL + separate identity provider | Maximum portability and control over schema, migrations and hosting | Highest operational burden: patching, backups, monitoring, secrets, availability, restore drills and secure deployment must all be owned | **Not appropriate until operational capacity exists** |

## Evidence checked on 2026-12-09
- Supabase pricing lists Free at 500 MB database, 1 GB file storage, 50,000 monthly active users and project pausing after one week of inactivity; Pro starts at US$25/month and lists daily backups retained for 7 days. Free does not include automatic backups. See https://supabase.com/pricing and https://supabase.com/docs/guides/platform/billing-on-supabase
- Supabase's current region list includes Mumbai (`ap-south-1`). Its region FAQ says the primary database, Auth, Storage and backups are hosted in the selected region, but some limited processing may occur outside it. See https://supabase.com/docs/guides/platform/regions and https://supabase.com/legal/privacy-resources/data-residency-and-transfers-faq
- Supabase RLS documentation requires explicit grants and per-operation policies with tests. Secret/service-role credentials bypass RLS and must remain server-side. See https://supabase.com/docs/guides/database/postgres/row-level-security and https://supabase.com/docs/guides/getting-started/api-keys
- Neon announced on 2026-10-02 that its Free plan includes 100 projects, 1 GB Postgres storage/project, 100 CU-hours/project/month, 10 branches/project, a 6-hour instant-restore window, Managed Better Auth and 5 GB Object Storage/project. See https://neon.com/blog/neon-free-plan-1-gb-per-project
- Neon's current region list includes Singapore but does not list India; project region is fixed after creation. See https://neon.com/docs/introduction/regions
- The detailed side-by-side evaluation and mandatory synthetic test gates are in `docs/20-provider-evaluation-and-synthetic-poc.md`.
Provider pricing, regions and capabilities change. Re-check official terms immediately before any provider selection or launch.

## Provisional direction
- Keep **PostgreSQL as the preferred database model** because the domain is relational and requires referential integrity, transactional workflows and tenant-scoped reporting.
- Keep FastAPI as the only public business API. The browser must never hold database service-role credentials or directly mutate protected financial records.
- Carry out the synthetic-data proof-of-concept in `docs/20-provider-evaluation-and-synthetic-poc.md`. For an India-first pilot, treat Supabase Mumbai as the current regional baseline and Neon Singapore as the comparison baseline; this is not a provider selection or legal-compliance conclusion.
- Do not select Firebase/Firestore for the core ledger-like relational model unless a documented future requirement justifies the trade-off.
- Do not implement production persistence, real authentication or upload storage until the provider, region, backup/recovery, cost, data-processing and security decisions are approved.

## Mandatory tenant-isolation invariants
1. Every tenant-owned row has a non-null organization_id; client-owned rows also have a client_id.
2. The server derives the actor from a verified session/token. Never trust user_id, organization_id, role or membership supplied by the browser as proof of access.
3. Every request checks active membership and role for the requested organization; revoked or suspended membership denies access immediately.
4. Every database read, update, delete, export and background job is scoped by the authorized organization and, where relevant, client.
5. Use composite foreign keys or equivalent constraints to prevent a child row from referencing a client belonging to another organization.
6. Use database row-level security as defense-in-depth where supported. Never assume RLS protects a request made with a bypass/service-role credential.
7. Audit actor, organization and timestamp are server-derived. Audit history is append-only to normal application roles.
8. Cross-tenant access attempts return a non-disclosing denial and are covered by automated negative tests.
9. Object storage paths include server-generated tenant ownership; access is private and granted only through short-lived, authorized downloads.
10. No real customer data is accepted until cross-tenant tests, restore drills, access revocation, retention/deletion and security review pass.

## Proof-of-concept acceptance tests
- Valid login and logout; session expiry and revocation.
- Membership role changes take effect on the next protected request.
- User from Organization A cannot list, read, modify, export or infer Organization B records by changing IDs, filters, pagination, URLs or request bodies.
- A background job cannot process a record outside its authorized organization.
- A client ID from another organization is rejected by database constraints and API authorization.
- RLS behavior is tested using the actual production-style database role and connection path, including any service-role bypass.
- Audit events cannot be edited/deleted by ordinary application roles.
- Private file access expires and cannot be reused by another tenant.
- Backup restoration is demonstrated in an isolated environment.
- Cost alerts, quotas and provider failure behavior are documented.

## Consequences
This deliberately delays real-data persistence until the trust boundary is proven. The current stateless preview remains development-only and synthetic-data-only. Free-tier availability is useful for experimentation, not proof of production suitability.

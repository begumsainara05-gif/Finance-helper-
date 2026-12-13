# Supabase Free-tier and zero-cost development guardrails

**Decision:** Finance Helper development POC uses the existing Supabase Free project in Mumbai (`ap-south-1`).  
**Budget ceiling:** ₹0 / US$0 per month. No paid upgrade, add-on, external service, or usage overage is authorized.  
**Data boundary:** synthetic/fabricated records only.  
**Status:** cost and deployment guardrails; not production approval.

## 1. Fixed project choice

- Use only the existing Finance Helper Supabase project in Mumbai (`ap-south-1`).
- Do not create another project for this work.
- Do not move, delete, rename, or modify the separate Sydney project.
- Verify the Mumbai project is still on the Free plan before any provider-side activity. The repository cannot verify the dashboard's current billing state.
- If the project is not on Free, stop. Do not change plans or add a payment method.

## 2. Hard $0 operating rules

The following are out of scope unless an authorized adult owner explicitly approves a new budget decision:

- Supabase Pro/Team, compute upgrades, extra disk, IPv4 add-on, custom domains, PITR, log drains, paid support or other paid add-ons.
- Paid backend/frontend hosting, paid worker compute, paid Redis, paid object storage, paid scanning services, paid SMTP/email delivery, paid monitoring or paid domains.
- Any service that requires a card, trial conversion, paid subscription, or usage-based billing.
- Automatic scale-up, paid overage, or a fallback that silently switches to a paid plan.

Do not enter payment details, upgrade a plan, enable an add-on, or provision another provider as part of this development stage. If a free quota is reached or a feature is unavailable, pause that feature and keep the project in synthetic/local development; never solve a quota problem by upgrading automatically.

## 3. Free-tier limits and operational consequences

The current Supabase Free plan listing includes, among other quotas:

- 500 MB database size per project.
- 5 GB egress and 5 GB cached egress.
- 1 GB file storage.
- 50,000 monthly active users.
- Up to two active Free projects.
- Free projects may pause after a week of low activity.

The Free plan does **not** include automatic database backups, point-in-time recovery, or an uptime SLA. These limits can change; re-check the official pricing page before any future provider-side change.

Consequences for this project:

1. Keep only small synthetic test fixtures in the database.
2. Do not store customer, taxpayer, GSTIN, invoice, bank, identity-document, or other real personal/business data.
3. Do not treat the Free project as durable production storage or as the only copy of important work.
4. A paused project is an expected Free-tier limitation, not a reason to upgrade.
5. Do not add scheduled keep-alive traffic just to prevent pausing.
6. Monitor usage in the dashboard. Stop synthetic load tests before approaching quotas.

## 4. Feature selection for the $0 stage

Allowed only after separate security review and synthetic acceptance:

- Supabase Free Postgres for isolated synthetic experiments.
- Supabase Auth Free features for synthetic test accounts, once the exact signing/JWKS configuration is verified.
- Small, non-sensitive test fixtures within included storage, only if a provider-backed storage test is approved.

Not enabled by this decision:

- Live customer authentication or customer accounts.
- Production API connection or production migrations.
- Real file uploads or taxpayer data.
- Paid or separately billed workers, Redis, scanners, backups, logging, or hosting.
- Production availability, recovery, or compliance claims.

## 5. Application and secret handling

- Never put database URLs/passwords, Supabase secret/service-role keys, JWT signing secrets, or privileged credentials in Git, chat, browser variables, or `VITE_*` variables.
- Do not create or rotate provider credentials during this documentation-only stage.
- Do not connect the application to the hosted database until reviewed migrations, role grants, provider-specific RLS tests, and the exact connection mode are approved.
- Keep tenant persistence routes and the production fail-closed guards disabled. The existing `database/poc/` SQL is not a production migration set.
- Do not enable paid or external infrastructure as an implicit dependency.

## 6. What can proceed at zero cost

- Continue local code changes and synthetic test development.
- Run the existing GitHub Actions CI suite.
- Prepare migration files and tests in a separate review branch, without applying them to the live project.
- Review the Supabase project configuration manually without changing billing or provisioning services.
- Keep production readiness marked NO-GO until all independent security, privacy, CA, recovery, and adult-owner release gates are satisfied.

## 7. Stop conditions

Stop provider-side work immediately if:

- The project is not on the Free plan.
- The dashboard requests an upgrade, payment method, paid compute, or paid add-on.
- A test or feature would exceed an included quota.
- A requested integration requires paid hosting or an external paid account.
- Any real customer/taxpayer data is proposed for upload.

Do not bypass a stop condition. Record the blocker and continue only with local synthetic tests.

## References

- [Supabase pricing](https://supabase.com/pricing)
- [Supabase Free project pausing](https://supabase.com/docs/guides/platform/free-project-pausing)
- [Supabase billing and quotas](https://supabase.com/docs/guides/platform/billing-on-supabase)
- [Finance Helper Supabase Mumbai integration runbook](94-supabase-mumbai-synthetic-integration-runbook.md)
- [Production architecture implementation contract](110-production-architecture-implementation-contract.md)

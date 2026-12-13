# Persistent Overview Dashboard

- Status: **development-only synthetic-data integration**
- Requires: verified OIDC session and selected active organization.

## Organization-scoped overview

- Active client count comes from the clients endpoint's server-reported `total_count`; the visible client names are limited to the first 100.
- Saved reconciliation history displays the latest 100 runs returned by the organization-scoped API.
- The latest run's exact-match and non-exact classification counts are read from its persisted detail response.
- Open exceptions are requested independently with a 100-item limit. The UI labels this as loaded cases, shows `100+` at the cap, and never presents it as a global total.
- A denied or unavailable endpoint is shown as an error rather than silently converted to a zero metric.
- Tenant data is cleared before loading a different selected organization; reads carry the verified bearer token and selected organization header.

## Boundaries

- No tax eligibility, liability, filing, or compliance conclusion is inferred from these operational counts.
- This is a read-only dashboard and does not mutate client, run, exception, membership, or audit records.
- The APIs remain development-only. Use synthetic records only; do not upload real taxpayer data.
- Secure production storage, file quarantine, production authentication and tenant isolation review, backup/restore, native GST format mapping, CA-reviewed rules, and deployment hardening remain release gates.

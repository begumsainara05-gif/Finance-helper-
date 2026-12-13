# Provider-Backed Staging Evidence Record — v0.1

**Status: BLOCKED — NO LIVE PROVIDER ACCEPTANCE HAS BEEN EXECUTED.** This record separates local CI proof from evidence that must come from an authorized, isolated provider project. It does not authorize account creation, paid upgrades, secrets, migrations, real taxpayer data or production deployment.

**Data rule:** synthetic fixtures only. The repository is public; never commit connection strings, API keys, JWT signing secrets, private keys, access tokens, real identities, client records or provider exports.

## 1. Current evidence snapshot

| Area | Existing engineering evidence | What it does not prove | Current gate |
|---|---|---|---|
| PostgreSQL tenant/RLS | PR #102 CI run 49083839399 and PR #103 CI run 49085163826 each recorded 4/4 jobs successful. The PostgreSQL job creates a disposable PostgreSQL 16 service, applies synthetic POC SQL, and runs tenant, identity, role, file-lifecycle and async-pool assertions. | No hosted Supabase connection; no live grants, default privileges, pooler, backups, region or account policy inspected. | LOCAL CI VERIFIED; PROVIDER BLOCKED |
| Runtime database role | CI creates an ephemeral finance_helper_api login in disposable PostgreSQL and checks role attributes/privilege separation using that actual login. | Does not prove the same role and grants work under Supabase platform roles, the chosen connection mode or actual hosted RLS policies. | LOCAL ROLE POC VERIFIED; PROVIDER BLOCKED |
| OIDC/Auth | Provider-neutral RS256/ES256 JWKS verifier, issuer/audience checks, claim bounds and Supabase-derived endpoint configuration have synthetic/unit-test coverage. | No real Supabase Auth project, asymmetric signing configuration, live JWKS rotation, synthetic account, provider logout or revocation behavior tested. | CODE/UNIT TESTS ONLY |
| Redis | CI starts disposable Redis and runs rate-limit/revocation-related integration tests. | No managed Redis endpoint, TLS/auth, persistence, eviction, failover, multi-instance behavior, quota or provider outage accepted. | LOCAL CI VERIFIED; PROVIDER BLOCKED |
| S3 quarantine | Private S3 adapter and strict configuration checks exist; adapter tests use controlled test doubles. | No real private bucket, KMS key, workload identity, public-access block, object versioning, CloudTrail or exact-version deletion receipt verified. | ADAPTER TESTS ONLY |
| ClamAV | Scanner client/worker protocol, stale-signature checks, fail-closed outcomes, lease handling and controlled test responses exist. | No isolated live daemon, patched image, signature-update path, network policy, mutual TLS or alerting verified. No real malware sample is required or permitted for this acceptance plan. | ADAPTER/WORKER TESTS ONLY |
| API readiness | Liveness/readiness separation and bounded PostgreSQL/Redis dependency probes are covered by synthetic tests. | No real provider endpoints or production deployment contacted. | LOCAL TESTS ONLY |
| Backup/recovery | Written restore runbook and acceptance plan exist. | No provider backup configuration, isolated restore drill, measured RPO/RTO or object/key recovery demonstrated. | NOT EXECUTED |
| Monitoring | Redacted structured access-event implementation and operations checklist exist. | No external log sink, metrics backend, paging route, retention/access policy or on-call rota configured. | NOT CONFIGURED |

## 2. Architecture state that must not be overstated

- backend/app/db/postgres.py is an explicit pool/transaction foundation. Its module documentation says it is not wired into application startup or routes pending verified identity mapping, membership and provider-specific roles.
- backend/app/auth/identity.py verifies provider-neutral OIDC identity. Supabase URL-derived issuer/JWKS/audience configuration is code support, not proof of a live Auth integration.
- The Supabase Mumbai runbook is preparation only. It explicitly forbids applying POC SQL directly to a live project.
- The S3/ClamAV worker runbook is a deployment specification. It records that no bucket, scanner daemon, IAM role or database service principal has been provisioned.
- FINANCE_HELPER_ENV=development and the development-only persistence boundary remain mandatory for the current POC. Do not change this to enable real data.

## 3. Authorized operator prerequisites

Only the responsible adult business owner / authorized infrastructure operator may decide whether to create a disposable staging project or incur provider costs. Before any connection:

- [ ] Confirm written approval for provider, account ownership, region and any potential charges.
- [ ] Confirm project is disposable, isolated and contains no customer data.
- [ ] Confirm Mumbai region (ap-south-1) if testing the provisional Supabase candidate; region is not production approval.
- [ ] Confirm the provider's current DPA, subprocessors, data-location terms and plan limitations with qualified counsel/privacy reviewer.
- [ ] Use separate staging identities, credentials, database, storage, queues and Auth client; do not reuse production credentials.
- [ ] Create secrets only in the provider/deployment secret manager. Never paste them into GitHub, issues, PR comments or chat.
- [ ] Record exact commit SHA, provider project identifier (non-secret), region, configuration revision and test window.
- [ ] Define an operator stop/cleanup procedure and verify no automatic paid upgrade is enabled.

If these prerequisites are not met, stop at local CI and mark provider acceptance BLOCKED.

## 4. Supabase Mumbai acceptance matrix

Use exact values displayed by the authorized project's Connect panel and Auth configuration. Do not guess hostnames, ports, role usernames, project refs or issuer URLs.

### Identity and session lifecycle
- [ ] Confirm asymmetric signing is enabled and the JWKS endpoint returns the public key matching the synthetic test token.
- [ ] Verify issuer, audience, subject, exp, iat and key ID against a synthetic account.
- [ ] Verify valid, expired, forged, wrong-issuer, wrong-audience and unknown-key tokens.
- [ ] Rotate a test signing key using the provider-supported process and prove JWKS refresh/rejection behavior.
- [ ] Test provider logout and shared server-side token revocation across two API instances.
- [ ] Test revoked membership and role downgrade on the next protected request.
- [ ] Confirm no email-based auto-linking and no browser-supplied role/org trust.

### PostgreSQL role, RLS and pooler
- [ ] Choose direct connection only if the backend host supports IPv6; otherwise use the documented shared session pooler. Use transaction pooler only when required and validate its constraints.
- [ ] Require TLS (sslmode=require or stricter; prefer verify-full with trusted CA where supported).
- [ ] Create reviewed custom roles through an approved migration process; do not run experimental database/poc scripts as production migrations.
- [ ] Prove runtime login has no superuser, BYPASSRLS, CREATEDB, CREATEROLE or replication privileges.
- [ ] Verify schema ownership, default privileges, grants, SECURITY DEFINER ownership/search_path/EXECUTE grants and forced RLS where appropriate.
- [ ] Test tenant SELECT/INSERT/UPDATE/DELETE and all API/export paths under the actual FastAPI connection role.
- [ ] Run concurrent cross-tenant requests through the exact selected pooler mode; prove transaction-local identity and organization context never leaks on commit, rollback, exception or cancellation.
- [ ] Prove resolver, API, intake, scanner and retention roles cannot exceed their separate grants.
- [ ] Verify migrations and rollback on a disposable provider database only after independent SQL review.

### Storage, scanning and cleanup
- [ ] Create a dedicated private test bucket with versioning, all public-access blocks, BucketOwnerEnforced ownership and SSE-KMS.
- [ ] Use separate workload identities for API intake, scanner and retention workers.
- [ ] Prove API intake cannot read/scan/promote arbitrary objects and scanner cannot delete or administer the bucket.
- [ ] Upload only benign synthetic CSV fixtures; verify opaque keys, exact object version and SHA-256 lineage.
- [ ] Prove wrong-tenant access and public access are denied.
- [ ] Run a controlled scanner adapter/daemon availability, timeout, malformed-response, stale-signature and unknown-verdict matrix; every uncertainty must fail closed.
- [ ] Verify only fresh, matching evidence for the exact object version and digest can promote a file.
- [ ] Verify retry exhaustion, dead-letter handling, lease fencing, orphan reconciliation and exact-version deletion receipt.
- [ ] Verify logs contain no file contents, credentials, GSTIN-like identifiers or raw provider error payloads.

### Operations and recovery
- [ ] Verify readiness fails when PostgreSQL or Redis is unavailable and recovers only after successful dependency checks.
- [ ] Configure private log sink, retention, read/export controls, metrics and alerts; test redaction end-to-end.
- [ ] Configure encrypted backups and object/key recovery. Perform a restore into a separate isolated destination.
- [ ] Measure RPO/RTO against values approved by the adult business owner; do not invent targets.
- [ ] Verify deletion/legal-hold and backup-expiry behavior with counsel-approved retention rules.
- [ ] Verify provider spend alerts and no unapproved automatic upgrade.

## 5. Redis acceptance matrix

Do not select a managed Redis provider or paid plan in this record. Once the adult operator approves a candidate:

- [ ] TLS and authentication are mandatory for remote connections.
- [ ] Store endpoint and credential only in the backend secret manager.
- [ ] Test shared rate-limit counters across at least two API instances.
- [ ] Test token revocation visibility across instances and after reconnect/restart.
- [ ] Test Redis outage, timeout, eviction, failover and recovery; authorization/revocation must fail closed according to the documented policy.
- [ ] Confirm no sensitive identity or token is stored in plaintext keys/values; use the approved fingerprint scheme.
- [ ] Confirm memory limits, eviction policy, persistence, backup and region terms.
- [ ] Record actual quotas/costs and alerts before any paid service is enabled.

## 6. Evidence record template

For every gate, capture:
- Gate ID and test case.
- Exact application commit and image/artifact digest.
- Provider, project identifier (non-secret), region and plan.
- Environment configuration revision (never secret values).
- Test identity/tenant fixture IDs (synthetic only).
- Start/end timestamps and timezone.
- Expected and actual result.
- Sanitized request/correlation IDs.
- Database role and pooler mode.
- Object version and digest where applicable.
- Logs/evidence URI in access-controlled storage.
- Operator and independent reviewer.
- Pass / Fail / Blocked, reason and remediation.
- Cleanup result and temporary identity/secret revocation.

A screenshot or green CI badge alone is not sufficient for a provider-specific gate.

## 7. Current decision

**NO-GO for provider-backed staging acceptance.** Local CI verifies selected code paths using disposable PostgreSQL/Redis and test doubles. It does not establish provider deployment or production integration. The authorized adult operator must approve any disposable staging resources and execute the live provider checks. Until that evidence exists, use synthetic local CI only and do not enable real taxpayer/client data.

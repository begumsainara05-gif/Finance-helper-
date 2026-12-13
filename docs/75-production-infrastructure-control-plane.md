# Production Infrastructure Control Plane and Acceptance Plan

Status: **architecture and release controls only; no cloud resources provisioned**.
Data policy: synthetic fixtures only. No provider, region, budget, legal entity, production credentials or on-call owner has been approved.

## Target isolation model

- Browser: static frontend only; no database, object-storage or scanner credentials.
- API: stateless service behind TLS ingress/WAF; exact HTTPS CORS allowlist; bounded request sizes/timeouts; shared authenticated Redis rate limiting; no direct public access to internal workers.
- Identity: managed OIDC provider with Authorization Code + PKCE, exact redirect URIs, issuer/audience validation, key rotation, provider-side logout/revocation and recovery flows.
- Data: managed PostgreSQL with TLS, encryption at rest, PITR, least-privilege roles, forced RLS where appropriate, migration role separated from runtime role, and transaction-pooler compatibility proven.
- Files: private versioned quarantine bucket/container, server-generated opaque keys, deny-public-access at account and bucket levels, encryption with documented key ownership, no direct browser access.
- Async: private queue with bounded leases/retries and dead-letter handling; scanner/parser/retention workers deployed separately with distinct identities and network policies.
- Operations: managed secrets/KMS, centralized redacted logs, metrics/alerts, immutable deployment artifacts, dependency scanning, backup monitoring and isolated restore drills.

## Environment matrix

| Control | Development | Staging | Production |
|---|---|---|---|
| Data | Synthetic only | Synthetic only until approval | No customer data until explicit release gate |
| Accounts/projects | Isolated developer resources | Separate account/project | Separate account/project |
| Credentials | Local/dev-only | Dedicated staging identities | Runtime secret manager only |
| Database | POC schema | Production-shaped synthetic DB | Approved managed PostgreSQL only |
| Object storage | No production adapter | Private quarantine test bucket | Private versioned bucket/container only |
| Scanner | Test fixtures only | Real isolated scanner with synthetic files | Approved scanner with monitored signature freshness |
| Queue/workers | Local test harness | Separate least-privilege workers | Isolated private worker runtime |
| Backups | Disposable | Restore rehearsals | Encrypted PITR plus scheduled restore drills |

## Deployment pipeline controls

1. CI validates tests, frontend build, backend tests, SQL assertions, dependency advisories and full-history secret scan.
2. Build once from a reviewed immutable commit; record commit SHA, dependency lockfiles, artifact digest and build provenance.
3. Publish artifact to a private registry; deploy the same digest to staging and production (no rebuild between environments).
4. Use short-lived workload identity to read runtime secrets; CI receives no production secrets and no production database access.
5. Apply schema migrations as a separate one-shot job with a migration-only identity; require backup/snapshot evidence and forward/rollback plan.
6. Run synthetic smoke tests and negative tenant/file-security tests in staging; verify alerts and rollback procedure.
7. Require independent reviewer approval and owner sign-off before production promotion.
8. Roll back application artifacts independently from database changes; use reviewed forward-fix migrations when rollback is unsafe.

## Resource and cost controls

Before provisioning, record provider, service, region, owner, monthly budget ceiling, usage quotas, autoscaling maximums, database connection ceiling, queue retention, object lifecycle and alert thresholds. Configure billing alerts and hard service limits where available. Do not provision paid services or select an India region without product-owner approval and privacy/legal review of data residency and subprocessors.

## Minimum production acceptance evidence

- [ ] Approved provider, region, data-flow map, data-processing terms and subprocessor inventory.
- [ ] Separate production/staging projects, databases, buckets, queues, keys and identity clients.
- [ ] TLS verified end-to-end; encryption/key ownership and rotation documented.
- [ ] Public object access denied at organization/account and bucket/container layers.
- [ ] Runtime identities least-privileged; no shared admin or schema-owner credentials.
- [ ] Secret manager, rotation, break-glass and access-review evidence.
- [ ] Database RLS/role tests run using the exact deployed runtime role and pooler.
- [ ] Scanner exact-version/digest evidence path and immutable transition operation independently reviewed.
- [ ] Queue retry/dead-letter, stale-lease and duplicate-delivery behavior tested.
- [ ] Monitoring/alerts tested with named on-call owner and incident playbooks.
- [ ] Encrypted backups configured; isolated restore drill meets approved numeric RPO/RTO.
- [ ] Security review, privacy/legal review, CA domain review and accessibility/device QA signed off.

## Explicit non-implementation statement

This document does not create cloud accounts, select vendors, provision databases/storage/queues, configure DNS/TLS, issue credentials, deploy containers, establish backups, or prove availability. No secrets should be pasted into chat, GitHub files, source code or CI logs. Provider selection and any paid provisioning require an authorized adult/business owner and accountable engineering/security review. Until then, retain the development-only and synthetic-data gates.

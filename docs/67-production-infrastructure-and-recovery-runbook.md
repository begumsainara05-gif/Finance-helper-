# Production Infrastructure and Recovery Runbook

Status: provider-neutral runbook template; no infrastructure provisioned.
Production and staging must use separate accounts/projects and credentials.
Data mode until sign-off: synthetic data only.

## Decisions required before provisioning
Record and approve hosting provider/service/region; managed PostgreSQL provider/region/version/HA/failover/pooler; private object storage region/encryption/versioning; queue and isolated worker runtime; key-management system and key owners; identity provider; email and abuse-protection services; budget ceiling, scaling limits, service owners and on-call contacts.

Do not select a provider or region by convenience alone. Do not place taxpayer data in any service until legal/privacy review and contractual terms are approved.

## Environment separation
- separate production, staging and development projects/accounts where supported
- separate databases, storage buckets, queues, keys, service identities and OAuth clients
- production credentials never available to local development or CI
- no production database snapshots copied into development or staging
- deny public object access; no wildcard CORS; exact application-origin allowlist
- deploy immutable artifacts from reviewed commits; pin dependencies and record build provenance
- least-privilege runtime roles; no application superuser or schema-owner role
- secrets supplied at runtime from a managed secret store; never commit or print them

## Database baseline
- TLS required for all connections; verify server certificate
- encryption at rest and key ownership documented
- application role has only required schema/table/function privileges
- RLS enabled and forced where appropriate; test with exact runtime role
- pool sizes/timeouts bounded; statement and transaction timeouts set
- migrations reviewed, versioned, rehearsed and have documented rollback/forward-fix
- privileged roles and break-glass credentials audited

## Backup and recovery acceptance
Define and approve numeric RPO and RTO before claiming recovery readiness. Evidence must include:
1. automated encrypted backups and point-in-time recovery configuration
2. backup access isolated from application credentials
3. retention and expiry behavior, including object storage and legal holds
4. restore into a clean isolated environment from a selected recovery point
5. integrity checks, schema/migration verification and application smoke tests after restore
6. measured recovery time and data loss against approved RTO/RPO
7. named owner, timestamp, artifacts and remediation for every failed drill
8. recurring schedule and alerting for missed/failed backups

A successful backup job is not proof restoration works.

## Monitoring and incident response
Monitor availability, latency, error rates, queue depth, database saturation, authentication failures, scanner verdicts, storage access denials, backup status and suspicious tenant access. Alerts must reach a named owner and have a tested escalation path.

Maintain playbooks for identity-provider/JWKS outage or signing-key compromise; suspected cross-tenant access; leaked credentials/secrets; malware detection and quarantine backlog; database corruption/outage/deletion; storage/queue outage and orphaned objects; and privacy incidents.

Logs must exclude taxpayer data, uploaded file contents, access/refresh tokens, passwords, signed URLs, database connection strings and scanner payloads. Restrict log access and set approved retention.

## Launch gate
No production deployment until providers/regions, access model, network boundaries, TLS, encryption, secrets, RLS, monitoring, rate limits, backup restore drill, incident response, cost controls and owner sign-offs are evidenced. This runbook does not provision or verify cloud resources.

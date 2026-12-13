# Production Monitoring and Incident Operations Checklist

**Status: OPERATIONS DESIGN — NOT CONFIGURED.** This document does not provision a log sink, metrics backend, paging destination or on-call rotation. Use synthetic events only.

## Ownership and access
Record service owner, primary/backup adult on-call operators, security incident lead, privacy/legal escalation contact, provider contacts, monitoring system/region, alert destination, approved retention and review date. Use named accounts, MFA, least privilege and periodic access reviews.

## Required signals
| Component | Signal | Threshold decision |
|---|---|---|
| API | Request rate, 5xx, latency percentiles | Owner-approved error/latency budget |
| Liveness | /api/v1/health availability | Agreed consecutive failures |
| Readiness | /api/v1/ready dependency checks | Remove instance from traffic on failure |
| PostgreSQL | Pool saturation, connection failures, query latency | Measured connection/latency limits |
| Redis | PING failure, latency, memory/eviction | Either security store unavailable |
| Storage | Access denied, policy drift, encryption/versioning failures | Any security-control drift |
| Scanner | Queue age, scan failures, signature freshness, dead letters | Stale signatures or processing backlog |
| Workers | Lease expiry, retries, dead letters | Repeated failures or queue backlog |
| Security | Authentication failures, rate limits, authorization denials | Sustained anomaly |
| Backup | Last successful backup and restore verification | Missed backup or overdue restore drill |
| Audit | Append-only write failures/gaps | Any required audit-write failure |

Set numeric thresholds from measured staging baselines and approved service objectives; do not invent generic limits. Metrics must not use email, GSTIN, organization/client IDs, invoice numbers, filenames, raw URLs, tokens or exception messages as labels.

## Log-sink acceptance
- [ ] Private authenticated sink; encrypted transport; write-only workload identity.
- [ ] Read/search/export access separately granted and audited.
- [ ] Retention/deletion approved in privacy register.
- [ ] Redaction verified at collector and downstream processor.
- [ ] Query strings, bodies, Authorization/Cookie headers, raw IP, user-agent, GSTIN, filenames, DSNs, tokens and provider payloads absent.
- [ ] Request IDs correlate support issues without exposing customer identity.
- [ ] Alert payloads contain minimum operational details.
- [ ] Log access and expiry tested.

Application access events currently contain server-generated request ID, method, route template, status and duration. This does not configure an external collector or prove downstream redaction.

## Synthetic alert exercises
Exercise PostgreSQL outage, Redis outage, storage policy drift, scanner unavailable/stale, suspected cross-tenant access, secret compromise, failed backup and failed restore. Record trigger, detection delay, recipient, runbook, acknowledgement, containment, escalation and result. Never create a real security incident to test paging.

## Incident handling
1. Declare severity and appoint an incident commander.
2. Contain affected processing/access paths; fail closed when a critical security dependency is unavailable.
3. Preserve minimum necessary evidence and protect integrity.
4. Revoke/rotate credentials through approved secret-management controls, never chat or source files.
5. Assess tenant/data scope with authorized reviewers.
6. Engage privacy/legal counsel for suspected personal-data incidents and follow approved notification obligations.
7. Recover only from a verified clean state; rerun tenant, file and audit integrity checks.
8. Record timeline, impact, decisions, communications and remediation.
9. Require explicit security-owner approval before resuming affected processing.
10. Complete post-incident review and track corrective actions.

## Sign-off
- Monitoring system:
- Redaction report:
- Access-control review:
- Retention approval:
- Alert exercise report:
- On-call owner:
- Incident tabletop report:
- Security reviewer/date/evidence:

**Current state: no production collector, metrics backend, paging, retention/access policy or on-call rota configured.**
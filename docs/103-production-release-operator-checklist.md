# Production Release Operator Checklist

**Status: NOT AUTHORIZED — CHECKLIST ONLY.** This is not deployment permission. Do not deploy, merge release branches, provision paid infrastructure, run production migrations or onboard real data based on this document alone. Requires accountable adult business owner and independent engineering/security/privacy/domain reviewers.

## Pre-release freeze
- [ ] Product scope and exclusions approved.
- [ ] Exact release commit and dependency lockfiles frozen.
- [ ] CI passes on the exact immutable commit.
- [ ] Full Git history and build artifacts scanned for secrets.
- [ ] Critical/high dependency vulnerabilities resolved.
- [ ] Artifact digest and build provenance recorded.
- [ ] No secrets, customer files or exports in Git, issue comments, CI logs or chat.
- [ ] Environment settings, feature flags and debug/test endpoints reviewed.

## Provider and environment
- [ ] Separate production/staging projects, databases, buckets, queues and identity clients.
- [ ] Provider, region, data residency, processors and contracts approved.
- [ ] Runtime secrets created by authorized operator in secret manager.
- [ ] Actual runtime login tested through actual pooler; RLS and every tenant/role boundary verified.
- [ ] Redis rate limiting and revocation tested during outage/reconnect.
- [ ] Private storage, versioning, KMS and workload identity reviewed.
- [ ] Scanner, queue and workers use separate least-privilege identities.
- [ ] No browser-side database/service-role credentials.
- [ ] TLS, exact CORS origins, ingress, rate limits and upload limits verified.

## Data, domain and legal
- [ ] Data protection register approved by qualified counsel/privacy reviewer.
- [ ] Privacy notice, terms, processor agreements and customer request workflow approved.
- [ ] Retention/deletion and legal-hold process approved.
- [ ] Qualified CA approves supported source formats, mappings, matching rules and workpaper wording.
- [ ] False-match/false-negative evaluation meets pre-approved thresholds.
- [ ] Support contact and escalation workflow ready.
- [ ] Pricing/billing and business commitments approved by responsible adult business owner.

## Operations and recovery
- [ ] Monitoring/log collector, access controls and retention configured and tested.
- [ ] Named primary/backup on-call and incident commander assigned.
- [ ] Alerts and escalation paths tested with synthetic events.
- [ ] Encrypted backups verified; isolated restore drill passes approved RPO/RTO.
- [ ] Migration/rollback plan rehearsed.
- [ ] Readiness returns 200 only when every production dependency is genuinely available.
- [ ] Synthetic staging smoke test passes.
- [ ] Manual accessibility and Android/browser QA passes.

## Controlled release procedure
1. Convene release review with accountable owner and independent reviewers.
2. Confirm every applicable gate is PASS with evidence, reviewer and date.
3. Approve exact commit, artifact digest, migration plan, maintenance window and rollback owner.
4. Verify backup immediately before schema change.
5. Apply reviewed migrations using migration-only identity, never runtime/service-role credentials.
6. Deploy immutable artifact and verify readiness, logs, alerts and synthetic workflow.
7. Confirm tenant isolation, authorization, upload quarantine and export controls.
8. Monitor agreed observation window and record results.
9. On critical failure, stop onboarding/processing and execute approved rollback or forward-fix.
10. Record release decision and stakeholder notification.

## Authorization record
- Product version / commit SHA / artifact digest:
- Migration version / production environment:
- Release owner / rollback owner:
- Security reviewer:
- Privacy/legal reviewer:
- CA/domain reviewer:
- Accessibility reviewer:
- Backup/restore evidence:
- Decision: APPROVED / REJECTED:
- Date/time and evidence URL:

Missing evidence, missing approval or unresolved blocker means **NO-GO**.
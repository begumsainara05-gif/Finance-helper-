# Documentation Index

This folder is the product and engineering source of truth for Finance Helper.

## Core product and architecture
- [01 Product Vision](01-product-vision.md)
- [02 Product Requirements](02-product-requirements.md)
- [03 Version 0.1 MVP](03-v0.1-mvp-scope.md)
- [04 Master Roadmap](04-master-roadmap.md)
- [05 UX/UI Design System](05-ux-ui-design-system.md)
- [06 System Architecture](06-system-architecture.md)
- [07 Data Model](07-data-model.md)
- [08 API & Integrations](08-api-and-integration-strategy.md)
- [09 Security & Privacy](09-security-privacy-and-compliance.md)
- [10 Reconciliation Engine](10-reconciliation-engine.md)
- [12 QA & Release](12-quality-testing-and-release.md)
- [14 Decision Log](14-decision-log-and-open-questions.md)
- [Official References](REFERENCES.md)

## Engineering and release evidence
- [75 Production Infrastructure Control Plane](75-production-infrastructure-control-plane.md) — target architecture and provider acceptance boundaries.
- [95 v0.1 Release Gate Matrix](95-v0.1-release-gate-matrix.md) — authoritative NO-GO gate register and evidence status.
- [96 CA Reconciliation Validation Workbook](96-ca-reconciliation-validation-workbook.md) — source schema, matching-rule and synthetic-corpus review for an independent practicing CA.
- [97 Data Protection & Retention Register](97-data-protection-and-retention-register.md) — data inventory, purposes, retention and privacy approval record.
- [98 Backup, Restore & Incident Runbook](98-backup-restore-and-incident-runbook.md) — recovery procedure and evidence record.
- [99 API Liveness and Readiness Probes](99-readiness-and-deployment-probes.md) — liveness/readiness semantics and dependency checks.
- [100 API Observability and Log Redaction](100-observability-and-log-redaction.md) — application access-event fields and redaction boundaries.
- [101 Manual Accessibility and Device QA](101-manual-accessibility-and-device-qa.md) — keyboard, screen-reader, zoom and Android QA record.
- [102 Production Monitoring and Incident Operations](102-production-monitoring-and-incident-operations.md) — metrics, log-sink, alert and on-call acceptance.
- [103 Production Release Operator Checklist](103-production-release-operator-checklist.md) — controlled release procedure and authorization record.
- [104 v0.1 Evidence Closure Ledger](104-v0.1-evidence-closure-ledger.md) — accountable owners and exact evidence needed to close each gate.
- [105 Synthetic Staging Acceptance Plan](105-synthetic-staging-acceptance-plan.md) — isolated tenant, file, dependency, reconciliation and recovery tests.
- [106 Provider-Backed Staging Evidence](106-provider-backed-staging-evidence.md) — distinguishes local CI from live Supabase, OIDC, Redis, S3 and ClamAV acceptance; records operator-only prerequisites.
- [107 CA Review Session Agenda](107-ca-review-session-agenda.md) — meeting agenda, required decisions, safe demonstration protocol and written outcome record.
- [108 v0.1 QA Execution Record](108-v0.1-qa-execution-record.md) — exact CI evidence, newly added browser regression coverage and remaining manual device/accessibility gates.
- [109 Release Operator Handoff](109-release-operator-handoff.md) — sequenced adult-owner, provider, legal, CA, security, recovery and device acceptance actions; no secrets or production changes are authorized.

## Experimental engineering artifacts

The `database/poc/` folder contains disposable, synthetic-data-only PostgreSQL experiments. They are not production migrations or proof of production readiness. Read each experiment's README before use.

- [22 FastAPI PostgreSQL Security Test Harness](22-fastapi-postgres-security-test-harness.md) — pooled connection and transaction-local tenant RLS regression tests.
- [22 API Security & Performance](22-api-security-performance-and-scalability.md) — session lifecycle, rate limiting, bounded database access and scaling acceptance gates.

## Governance

The v0.1 scope is authoritative for the first release. Roadmap features are not approved for implementation until they have a separate feature brief, dependency analysis, security/privacy review, acceptance criteria and release approval. Record material changes in the decision log.

Documentation is not legal, tax or security certification. Independent review and actual operational evidence are required before production. Until all applicable release gates are signed off, use synthetic data only and do not deploy or onboard customers.

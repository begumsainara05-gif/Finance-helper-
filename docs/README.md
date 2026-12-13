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
- [95 v0.1 Release Gate Matrix](95-v0.1-release-gate-matrix.md) — single source of truth for NO-GO blockers and evidence.
- [96 CA Reconciliation Validation Workbook](96-ca-reconciliation-validation-workbook.md) — independent tax-domain review template.
- [97 Data Protection & Retention Register](97-data-protection-and-retention-register.md) — data inventory and privacy-review record.
- [98 Backup, Restore & Incident Runbook](98-backup-restore-and-incident-runbook.md) — recovery procedure and evidence record.
- [99 API Liveness and Readiness Probes](99-readiness-and-deployment-probes.md) — liveness/readiness semantics and dependency checks.
- [100 API Observability and Log Redaction](100-observability-and-log-redaction.md) — access-event fields and redaction boundaries.
- [101 Manual Accessibility and Device QA](101-manual-accessibility-and-device-qa.md) — keyboard, screen-reader, zoom and Android QA record.
- [102 Production Monitoring and Incident Operations](102-production-monitoring-and-incident-operations.md) — metrics, log-sink, alert and on-call acceptance.
- [103 Production Release Operator Checklist](103-production-release-operator-checklist.md) — controlled release procedure and authorization record.
- [75 Production Infrastructure Control Plane](75-production-infrastructure-control-plane.md) — target isolation and provider acceptance plan.

## Experimental engineering artifacts

The `database/poc/` folder contains disposable, synthetic-data-only PostgreSQL experiments. They are not production migrations or proof of production readiness. Read each experiment's README before use.

## Governance

The v0.1 scope is authoritative for the first release. Roadmap features are not approved for implementation until they have a separate feature brief, dependency analysis, security/privacy review, acceptance criteria and release approval. Record material changes in the decision log.

The documentation is not legal, tax or security certification. Independent review and actual operational evidence are required before production.

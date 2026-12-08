# QA, Testing and Release Management

## Test layers
Unit, integration, API contract, end-to-end, security, accessibility, performance and recovery tests.

## Critical scenarios
Malformed/wrong-format files; missing columns; duplicate uploads/invoices; number-format differences; tax mismatches; credit/debit notes; amendments; large imports; worker crash/retry; permission changes; cross-tenant ID manipulation; unauthorized exports; ruleset changes and backup restoration.

## Environments
Development and CI use synthetic data. Staging uses synthetic or properly anonymized data. Production contains only authorized customer data.

## Release gates
Approved scope and acceptance criteria; code review; automated and manual regression; security/accessibility review; migration and rollback plan; monitoring; release notes; support and incident readiness.

## Versioning
Use semantic versioning where practical. Prefer additive migrations. Keep rollback paths and never use deletion of customer data as a rollback shortcut. Feature flags support staged rollout but do not replace release governance.

## Definition of done
Requirements, implementation, tests, manual QA, documentation, security review where relevant and release notes are complete.

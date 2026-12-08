# System Architecture

## Architecture decision
Start with a modular monolith unless measured scale or team ownership justifies service separation. Avoid premature microservices.

## Logical components
Web client; backend API; identity/access; organization/client management; file import/parser; canonical records; reconciliation engine; exception workflow; reporting/export; audit; background workers; relational database; encrypted object storage; monitoring.

## Dependency direction
UI → API → application services → domain modules → repository interfaces. Provider SDKs and UI code must not own domain rules.

## Processing flow
Authorize upload → quarantine file → validate type/size/schema and scan → parse into staging records → show errors/preview → user confirms → commit canonical records → queue reconciliation → persist immutable run/results → review → export.

## Reliability
Use asynchronous jobs, idempotency keys, bounded retries, visible failure states and transactional state changes. A retry must not duplicate committed imports. Preserve source files and ruleset versions needed to reproduce a run.

## Future seams
Define interfaces only when needed for accounting connectors, banking data providers, messaging providers, tax-submission providers and AI inference. These seams do not authorize implementation of those integrations in v0.1.

## Environments
Development, CI/test, staging and production are isolated. Development/staging use synthetic or properly anonymized data only. Secrets are environment-specific and never committed.

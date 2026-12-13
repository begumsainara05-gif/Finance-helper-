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


## API security and performance validation

Before protected APIs are enabled, test token signature/issuer/audience/expiry validation, refresh rotation and revocation, active-membership enforcement, cross-tenant denial and rate-limit behavior across multiple workers.

Before a public pilot, establish synthetic load-test baselines for p50/p95/p99 latency, throughput, error rate, database pool wait/saturation, query duration and resource use. Test upper-bound file sizes, concurrent imports, timeouts, retries, overload and graceful shutdown. Agree on service objectives from measured results rather than promising unverified response times.

Load balancing is not a v0.1 prerequisite. Before adding replicas, prove stateless API behavior, shared rate-limit state, safe connection budgeting, health/readiness probes and graceful connection draining. See [22 API Security & Performance](22-api-security-performance-and-scalability.md).

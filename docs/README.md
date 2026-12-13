# Documentation Index

This folder is the product and engineering source of truth for Finance Helper.

| Document | Scope |
|---|---|
| [01 Product Vision](01-product-vision.md) | Vision, customer hypothesis and principles |
| [02 Product Requirements](02-product-requirements.md) | Users, journeys and requirements |
| [03 Version 0.1 MVP](03-v0.1-mvp-scope.md) | Exact first-release scope and exclusions |
| [04 Master Roadmap](04-master-roadmap.md) | Sequencing and dependencies for future capabilities |
| [05 UX/UI Design System](05-ux-ui-design-system.md) | Familiar, accessible interaction design |
| [06 System Architecture](06-system-architecture.md) | Modules, boundaries and processing flow |
| [07 Data Model](07-data-model.md) | Core entities, tenancy and lifecycle |
| [08 API & Integrations](08-api-and-integration-strategy.md) | API and provider strategy |
| [09 Security & Privacy](09-security-privacy-and-compliance.md) | Security, privacy and compliance gates |
| [10 Reconciliation Engine](10-reconciliation-engine.md) | Deterministic matching and explainability |
| [11 Automation & AI](11-automation-and-ai.md) | Deferred AI capabilities and safeguards |
| [12 QA & Release](12-quality-testing-and-release.md) | Test strategy and release gates |
| [13 Business & GTM](13-business-model-and-go-to-market.md) | Pricing hypotheses and CA distribution |
| [14 Decision Log](14-decision-log-and-open-questions.md) | Decisions and unresolved questions |
| [Official References](REFERENCES.md) | Starting points for domain/legal verification |
| [15 Implementation Baseline](15-implementation-baseline.md) | Stack decision, current code status and next steps |
| [16 Import & Reconciliation Preview](16-import-and-reconciliation-preview.md) | Development CSV contract, limits, deterministic rules and safety boundary |
| [17 Auth & Database ADR](17-auth-database-architecture-decision.md) | Provider comparison, provisional Postgres direction and tenant-isolation invariants |
| [18 Interaction Quality Gates](18-interaction-quality-gates.md) | Functional-control inventory, UI test expectations and current audit findings |
| [19 PostgreSQL Schema & Tenant Safety](19-postgresql-schema-and-tenant-safety-plan.md) | Provider-neutral relational schema, tenant constraints, authorization flow and migration gates |
| [20 Provider Evaluation & Synthetic POC](20-provider-evaluation-and-synthetic-poc.md) | Current Supabase/Neon comparison, region and cost evidence, and mandatory synthetic-only acceptance gates |
| [21 Tenant RLS Experiment](../database/poc/RLS-POC.md) | Synthetic-only PostgreSQL row-level security policies, isolation tests and limitations |
| [23 Authentication & Account Access](23-authentication-and-account-access.md) | Integrated development OIDC, session invalidation, organization membership and production identity blockers |
| [24 Provider Identity Mapping POC](24-provider-identity-mapping-poc.md) | Synthetic issuer+subject mapping constraints and account-linking boundaries |
| [25 Premium Authentication UI](25-premium-auth-experience-design.md) | Approved cream-and-cocoa visual specification for future auth screens |
| [26 Role-Based Authorization POC](26-role-based-authorization-poc.md) | Synthetic role-specific PostgreSQL policies and denied-action assertions |
| [27 PostgreSQL Connection Foundation](27-postgresql-connection-foundation.md) | Explicit PostgreSQL pool configuration and transaction-local tenant context |
| [28 Async PostgreSQL Pool Integration](28-async-postgres-pool-integration.md) | Real PostgreSQL 16 async pool, transaction context reset and concurrent tenant tests |
| [29 Server-Side Identity & Membership Resolution](29-server-side-identity-membership-resolution.md) | Restricted resolver role, issuer+subject lookup and active organization membership repository |
| [30 Same-Transaction Tenant Authorization](30-same-transaction-tenant-authorization.md) | Resolve identity, re-check active membership and enforce role permission in the same transaction as protected SQL |
| [31 FastAPI Tenant Authorization Dependency](31-fastapi-tenant-authorization-dependency.md) | Reusable fail-closed FastAPI dependency and route integration |
| [32 Application Database Pool Lifecycle](32-application-database-pool-lifecycle.md) | Optional pool startup/shutdown ownership and safe startup errors |
| [33 Connection Pooler Compatibility](33-connection-pooler-compatibility.md) | Supabase pooling modes, transaction-local role safety and provider-selection gates |
| [34 Public Repository Readiness](34-public-repository-readiness.md) | Tracked-file screening, exposure/licensing considerations and publication checks |
| [35 Durable Workflow Schema POC](35-durable-workflow-schema-poc.md) | Synthetic-only schema for import lifecycle, matches, exception workflow and audit events |
| [36 Tenant-Authorized Client API POC](36-tenant-authorized-client-api-poc.md) | Development-only client endpoints with membership, role and RLS checks |
| [37 Tenant-Authorized Exception Workflow API POC](37-tenant-authorized-exception-workflow-api-poc.md) | Development-only exception queue, comments, assignment and status lifecycle |
| [38 Tenant-Scoped Audit History API POC](38-tenant-scoped-audit-history-api-poc.md) | Development-only read-only audit history |
| [39 Persistent Import and Reconciliation API POC](39-persistent-import-and-reconciliation-api-poc.md) | Development-only CSV import persistence, idempotency, run execution and source lineage |
| [40 Frontend Persistent Workflow Integration POC](40-frontend-persistent-workflow-integration-poc.md) | Provider-neutral OIDC PKCE session and persistent workflow UI |
| [41 Persistent Exception and Audit Workspace POC](41-persistent-exception-audit-workspace-poc.md) | Authenticated exception queue, comments, status, assignment and audit views |
| [42 Verified Organization and Member Directory POC](42-verified-organization-and-member-directory-poc.md) | Active organization discovery and restricted member picker |
| [43 Persistent Client Workspace Management UI](43-persistent-client-workspace-management-ui.md) | Authenticated client search, filters, pagination, create and archive controls |
| [44 Persistent Practice Reports and Audit Workspace](44-persistent-practice-reports-and-audit-workspace.md) | Saved run history, traceable result detail, safe CSV export and audit events |
| [45 Persistent Overview Dashboard](45-persistent-overview-dashboard.md) | Organization-scoped operational snapshot and workflow shortcuts |
| [46 Premium Client and Exception Workspaces](46-premium-client-and-exception-workspaces.md) | Safer client archival, status-filtered exceptions and tenant-safe refresh behavior |
| [47 Reconciliation Upload and Run UX Hardening](47-reconciliation-upload-and-run-ux-hardening.md) | CSV selection checks, file metadata and mutually exclusive preview/persisted operations |
| [48 Current Development Status and Release Gates](48-current-development-status-and-release-gates.md) | Implemented development workflows, validation evidence, production blockers and next engineering sequence |
| [49 Session Expiry and Revocation Handling](49-session-expiry-and-revocation-handling.md) | Client invalidation on API 401, 403 distinction and local session cleanup |
| [50 Tenant Authorization Dependency Lifecycle Tests](50-tenant-authorization-dependency-lifecycle-tests.md) | Commit, rollback, generator-close and cancellation cleanup regression coverage |
| [51 OIDC Callback Failure Hardening](51-oidc-callback-failure-hardening.md) | Clear temporary PKCE values on provider errors and reject invalid callback state before token exchange |
| [52 Browser Authentication Temporary-State Cleanup](52-browser-auth-temporary-state-cleanup.md) | Clear transient OAuth state on sign-out, session invalidation and failed sign-in initiation |
| [53 Persistent Organization Team Directory](53-persistent-organization-team-directory.md) | Read-only team directory using authenticated organization membership API |
| [54 Tenant Switch Async Response Isolation](54-tenant-switch-async-response-isolation.md) | Ignore stale report and exception responses after changing organization workspaces |
| [55 Client and Reconciliation Tenant-Switch Guards](55-client-and-reconciliation-tenant-switch-guards.md) | Guard client mutations and persistent reconciliation results across organization changes |
| [56 API Route Authorization Inventory](56-api-route-authorization-inventory.md) | Every versioned route, required permission, role access and intentionally public development route |
| [57 Complete Role Permission Matrix Integration Tests](57-complete-role-permission-matrix-integration-tests.md) | Every role checked against every supported tenant permission in PostgreSQL integration tests |
| [58 Exception Assignment Revocation Lifecycle](58-exception-assignment-revocation-lifecycle.md) | Tenant-scoped, auditable and idempotent exception assignment revocation |

| [59 Persistent Import Upload Boundary Tests](59-persistent-import-upload-boundary-tests.md) | HTTP content-type, byte-limit, empty-body and idempotency-key boundary regression tests |

| [60 Reconciliation Run Idempotency Concurrency](60-reconciliation-run-idempotency-concurrency.md) | Organization-scoped advisory locking and concurrent first-request regression tests for persistent reconciliation runs |

| [95 v0.1 Release Gate Matrix](95-v0.1-release-gate-matrix.md) | Single source of truth for release blockers, required evidence and sign-off |
| [96 CA Reconciliation Validation Workbook](96-ca-reconciliation-validation-workbook.md) | Independent tax-domain review checklist and synthetic edge-case corpus |
| [97 Data Protection & Retention Register](97-data-protection-and-retention-register.md) | Data inventory, minimization, retention decisions and privacy-review record |
| [98 Backup, Restore & Incident Runbook](98-backup-restore-and-incident-runbook.md) | Isolated restore drill, RPO/RTO and incident response procedure |

## Experimental engineering artifacts

The `database/poc/` folder contains disposable, synthetic-data-only PostgreSQL experiments. They are not production migrations or proof of production readiness. Read each experiment's README before using it.

## Governance

The v0.1 scope is authoritative for the first release. Roadmap features are not approved for implementation until they have a separate feature brief, dependency analysis, security/privacy review, acceptance criteria and release approval. Record material changes in the decision log.
| [74 File Scan Evidence Policy](74-file-scan-evidence-policy.md) | Implemented fail-closed evidence validation core and remaining scanner/storage integration gates |
| [75 Production Infrastructure Control Plane](75-production-infrastructure-control-plane.md) | Environment isolation, deployment controls, infrastructure acceptance and release evidence |
| [76 Atomic File Lifecycle and Retention](76-atomic-file-lifecycle-and-retention.md) | Database-enforced scan transitions, least-privilege workers, retention deletion outbox, leases and legal holds (synthetic POC) |

- [API liveness and readiness probes](99-readiness-and-deployment-probes.md)

- [API observability and log redaction](100-observability-and-log-redaction.md)

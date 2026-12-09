# Decision Log and Open Questions

## Baseline decisions
- India-first CA reconciliation operations product: proposed direction.
- Initial buyer hypothesis: small/mid-sized CA practices; validate.
- v0.1 is import-first with deterministic reconciliation and exception management.
- AI, filing, banking, payment controls, supplier messaging and complex ERP integrations are future roadmap candidates, not v0.1 scope.
- Human approval for tax-sensitive, financial and external actions.
- Synthetic data only in prototypes/test environments.
- Familiar, low-friction UX; do not copy Meta branding or proprietary assets.
- PostgreSQL is the preferred data model for the relational domain; provider selection remains deferred pending synthetic proof-of-concept and security/operations review (ADR-001).

## Engineering decision — 2026-12-10
- **ADR-002: Transaction-local PostgreSQL role switching.** Remove `RESET ROLE` from the tenant authorization transaction and use `SET LOCAL ROLE` for both resolver and application roles. Rationale: transaction-pooling connections must not depend on session state; Supabase documents transaction mode for short-lived transactions and documents session-state limitations. This is a code-level compatibility improvement, not proof of provider compatibility or a provider selection. Evidence and remaining gates: `33-connection-pooler-compatibility.md`.

## Open product questions
Which firm segment has the strongest unmet need? Which file formats are common? How much time is spent per client? Which mismatch categories are costly? What tools are used today? What would trigger switching? What price and support burden are viable?

## Open technical questions
Exact supported file schemas/versions; file limits; stack and hosting; auth implementation; storage region; recovery objectives; CA-reviewed test corpus; provider selection, JWT verification path, RLS execution model, private object storage and restore evidence.

## Open legal questions
Applicable DPDP provisions at launch; processor/controller roles; authorized GSTN/GSP/ASP routes; filing approvals; supplier messaging consent; banking partner permissions.

## Change control
Every material change records ID, date, requester/approver, problem, options, decision, impacted modules/docs, migration, security/privacy impact and release status. Update this log before implementation.

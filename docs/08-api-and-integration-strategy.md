# API and Integration Strategy

## API rules
Backend is the source of truth. Use authenticated, authorized, versioned endpoints; server-side validation; stable error codes; pagination; idempotency for retryable actions; and redaction of sensitive values.

## Proposed v1 resources
/organizations · /clients · /clients/{clientId}/periods · /imports · /reconciliation-runs · /exceptions · /exports · /audit-events. Final schemas must be generated from the selected implementation.

## Connector contract
Each adapter documents provider/version, authentication, customer authorization, scopes, quotas, retry rules, errors, retention, revocation and health status.

## GST integrations
Do not assume unrestricted GST portal APIs. Verify current official GSTN/GSP/ASP/IRP routes, onboarding, sandbox, approvals and terms for the exact use case. v0.1 uses customer-provided supported exports. Never collect GST portal passwords or OTPs.

## ERP
One connector at a time: read-only extraction → mapping preview → validation → import → sync monitoring. Write-back requires separate approval.

## Banking
Only lawful consent-based routes and qualified partners. Read-only first; no credential scraping.

## Messaging
Verified contact, appropriate consent, preview, authorized human approval, approved provider/template, delivery tracking, opt-out and audit. No autonomous sending.

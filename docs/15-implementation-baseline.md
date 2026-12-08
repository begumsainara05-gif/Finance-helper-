# Implementation Baseline — v0.1

## Status
Initial application foundation committed on `feat/v0.1-foundation`. This is an interface prototype only; it is not production-ready and does not yet process customer files or persist records. The exception status/notes and team assignments are browser-session demonstrations only; the report export contains fixed synthetic sample figures.

## Stack decision
- React 18 + TypeScript for typed, component-based UI.
- Vite for a lightweight development server and production build.
- Lucide React for consistent interface icons.
- CSS design tokens and responsive styles; no heavy UI framework.
- Python + FastAPI for the modular-monolith API; pytest for backend tests.
- GitHub Actions workflow checks the frontend build and backend tests on pushes and pull requests.
- A GitHub Codespaces devcontainer installs frontend dependencies and automatically starts a private forwarded preview on port 5173 for phone-based interface review.
- Backend/database/provider choices remain open pending a deployment and security review. The documented modular-monolith architecture remains authoritative.

## Current implementation
- Responsive application shell and navigation.
- Overview dashboard with synthetic practice metrics.
- Client list with local search.
- Reconciliation run overview with synthetic records.
- Exception queue with local search.
- Demo-data notice and explicit placeholders for incomplete modules.

## Data and safety
All visible client names, GSTIN-like identifiers, invoice references and amounts are fabricated demonstration data. Do not replace these with real taxpayer information in this frontend-only prototype. No authentication, authorization, database, file upload, tax calculation or export is implemented yet.

## Next implementation sequence
1. Validate this UI with mobile and desktop viewport testing using the Codespaces preview.
2. Confirm exact supported GSTR-2B and purchase-register file formats and versions with a CA-reviewed sample corpus.
3. Define backend runtime, database, object storage, authentication and tenant authorization.
4. Implement secure upload quarantine, schema validation and staging preview.
5. Implement deterministic, versioned reconciliation only after the rules and tolerances are CA-reviewed.

## Scope exclusions
Automated GST filing, AI agents, banking integrations, payment holds/execution, supplier messaging and autonomous tax decisions remain excluded from v0.1.

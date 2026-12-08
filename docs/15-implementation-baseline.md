# Implementation Baseline — v0.1

## Status
Initial application foundation and development-only reconciliation preview APIs committed on `feat/v0.1-foundation`. The UI remains a prototype; the API validates a standard CSV template and compares canonical records without persistence. It is not production-ready. The exception status/notes and team assignments are browser-session demonstrations only; the report export contains fixed synthetic sample figures.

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
- Exception queue with session-only status and note interactions.
- Reports workspace with fixed synthetic CSV export.
- Team assignment preview with session-only assignments.
- Settings preview with session-only preferences.
- FastAPI health endpoint.
- Bounded standard-template CSV preview endpoint (4 MiB, 5,000 rows; no persistence).
- Stateless deterministic reconciliation preview with duplicate, exact, partial and one-sided missing categories.
- Backend tests for import validation, limits, production disablement and reconciliation classifications.

## Data and safety
All visible client names, GSTIN-like identifiers, invoice references and amounts are fabricated demonstration data. The CSV API accepts only the documented standard template and does not store submitted bytes or records; nevertheless, use synthetic fixtures only because the API has no authentication, tenant isolation, malware scanning or quarantine. Its conservative comparison is not CA-approved tax logic and does not determine ITC eligibility. The frontend is not connected to these API endpoints yet.

## Next implementation sequence
1. Connect the import and reconciliation UI to the development preview APIs.
2. Confirm native GSTR-2B and purchase-register file formats with a CA-reviewed sample corpus.
3. Select and implement authentication, organization membership, database and tenant authorization.
4. Implement secure quarantine, malware scanning, encrypted storage, durable import jobs and audit events.
5. CA-review rules and test precision/recall before enabling real business workflows.

## Scope exclusions
Automated GST filing, AI agents, banking integrations, payment holds/execution, supplier messaging and autonomous tax decisions remain excluded from v0.1.

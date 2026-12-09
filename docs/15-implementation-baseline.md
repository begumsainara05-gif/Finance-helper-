# Implementation Baseline — v0.1

## Status
Initial application foundation and development-only reconciliation preview APIs committed on `feat/v0.1-foundation`. The UI remains a prototype; the API validates a standard CSV template and compares canonical records without persistence. The overview and report metrics now derive from the latest in-memory reconciliation preview when one exists; before a run, sample dashboard figures are explicitly illustrative. The app is not production-ready.

## Stack decision
- React 18 + TypeScript for typed, component-based UI.
- Vite for a lightweight development server and production build.
- Lucide React for consistent interface icons.
- CSS design tokens and responsive styles; no heavy UI framework.
- Python + FastAPI for the modular-monolith API; pytest for backend tests.
- GitHub Actions workflow checks the frontend build and backend tests on pushes and pull requests.
- A GitHub Codespaces devcontainer installs frontend and backend dependencies, starts FastAPI on private port 8000 and Vite on private port 5173, and proxies browser API requests to FastAPI.
- Backend/database/provider choices remain open pending a deployment and security review. The documented modular-monolith architecture remains authoritative.

## Current implementation
- Responsive application shell and navigation.
- Overview dashboard with synthetic practice metrics.
- Client list with local search.
- Two-file standard-CSV import, validation and staging preview connected to FastAPI.
- Stateless conservative reconciliation results with field-level differences, paginated classifications, downloadable CSV workpaper and a clearly labelled session-only recent-run list.
- Downloadable synthetic GSTR-2B and purchase-register fixtures.
- Exception queue with session-only status/notes; the latest completed reconciliation preview supplies its generated exception cases. Review status and notes survive in-app navigation but reset on refresh.
- Team assignment preview uses the latest preview's generated cases, with assignments held in app memory across navigation and reset on refresh.
- Reports workspace summarizing the latest in-memory reconciliation preview and exporting a result workpaper; an empty state appears before the first run.
- Settings preview with session-only preferences.
- Sidebar safety reminder now accurately toggles the demo notice; the overview period is presented as a static demo label rather than a non-functional data filter.
- File pickers are disabled during an active reconciliation request; changing either source file invalidates both old validation previews and the previous result.
- FastAPI health endpoint.
- Bounded standard-template CSV preview endpoint (4 MiB, 5,000 rows; no persistence).
- Stateless deterministic reconciliation preview with duplicate, exact, partial and one-sided missing categories.
- Backend tests for import validation, limits, production disablement, reconciliation classifications, baseline security headers, default API-docs disablement, malformed CSV handling and configured CORS allowlist behavior.

## Data and safety
All visible client names, GSTIN-like identifiers, invoice references and amounts are fabricated demonstration data. The CSV API accepts only the documented standard template and does not store submitted bytes or records; nevertheless, use synthetic fixtures only because the API has no authentication, tenant isolation, malware scanning or quarantine. Its conservative comparison is not CA-approved tax logic and does not determine ITC eligibility. The Reconciliation workspace is connected to these API endpoints through the Vite development proxy. It holds validated rows/results in browser memory only; nothing is persisted.

## Security baseline currently implemented
- API responses include no-store, no-cache, MIME-sniffing, framing, referrer and browser-permission headers.
- CORS uses an explicit origin allowlist, rejects wildcard configuration and does not reflect untrusted origins.
- Interactive API documentation and the OpenAPI schema are disabled unless the development environment is explicitly enabled.
- These are baseline hardening measures only; they do not replace authentication, authorization, tenant isolation, CSRF strategy for future cookie sessions, rate limiting, malware scanning, encrypted persistence or a production security review.

## Quality and architecture records
- `docs/17-auth-database-architecture-decision.md` compares database/authentication options and defines mandatory tenant-isolation invariants. PostgreSQL is the provisional data-model direction; no provider is selected.
- `docs/18-interaction-quality-gates.md` defines the control inventory, interaction acceptance criteria and release-blocking UI defects.
- Frontend interaction tests are configured with Vitest, jsdom and React Testing Library. They cover navigation and keyboard activation, client search/filter composition, exception search/status/note persistence and keyboard-only note submission, assignments, settings, disabled actions, reconciliation success/error/reset, result pagination, stale-result invalidation on file replacement, and report CSV export encoding/formula neutralization.
- CI runs the interaction suite before the production build. jsdom coverage does not replace real-browser responsive, cross-browser or assistive-technology testing.

## Next implementation sequence
1. Add browser-level smoke coverage for the highest-risk journeys and verify actual CSV downloads, narrow mobile layouts, cross-browser behavior and assistive-technology compatibility.
2. Confirm native GSTR-2B and purchase-register file formats with a CA-reviewed sample corpus.
3. Run synthetic-data proof-of-concepts for the shortlisted PostgreSQL/auth options; decide region, backup/recovery and operating costs.
4. Implement authentication, organization membership and tenant authorization only after the architecture decision is approved.
5. Implement secure quarantine, malware scanning, encrypted storage, durable import jobs and audit events.
6. CA-review rules and test precision/recall before enabling real business workflows.

## Scope exclusions
Automated GST filing, AI agents, banking integrations, payment holds/execution, supplier messaging and autonomous tax decisions remain excluded from v0.1.

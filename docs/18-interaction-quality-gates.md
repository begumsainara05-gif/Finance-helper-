# Interaction Quality Gates

- Status: Required engineering checklist for every v0.1 UI change
- Date: 2026-12-09

## Core rule
Every visible control must have one of three explicit states:
1. **Functional:** its label accurately describes an action and the action works.
2. **Disabled / not yet available:** it is visibly disabled, cannot be activated by keyboard or pointer, and explains why.
3. **Informational:** it is not styled or announced as an interactive control.

No decorative element may masquerade as a button. No button may silently do something different from its label.

## Interaction inventory
For each route/section, record every button, link, select, input, switch, file picker, row action and keyboard interaction. For each control document:
- accessible name and role
- enabled/disabled state and reason
- expected action and resulting state/navigation
- loading, success, empty and error states
- keyboard behavior and focus visibility
- mobile behavior and touch target
- whether the action is session-only or persisted
- test that proves the behavior

## Required behavior tests
### Navigation and shell
- Every navigation item opens the matching section.
- Mobile menu opens; selecting a destination closes it.
- Scrim and close control close the mobile navigation.
- Active navigation and breadcrumb always agree.
- Disabled workspace switching and notification controls cannot activate and explain their unavailable state.

### Clients
- Search matches client name and GSTIN, case-insensitively.
- Status filter composes with search rather than replacing it.
- Empty state appears when no record matches.
- Add-client control remains disabled until authenticated, authorized persistence exists.

### Reconciliation
- Template and synthetic sample downloads produce valid, correctly named CSV files; download object URLs remain alive briefly before revocation so browsers can begin the transfer.
- File selection displays the selected filename; replacing either file invalidates the previous result.
- Oversized files are rejected before upload.
- Run is disabled until both files are selected and while a request is in progress.
- Double submission is prevented.
- API errors are visible and actionable; partial upload failure never appears as a successful run.
- Results, counts, pagination, exception queue and report all refer to the same latest successful run.
- Clearing removes selected files, previews, result and dependent exception/assignment state.
- CSV export includes the latest result only and safely neutralizes spreadsheet-formula cells.

### Exceptions and assignments
- Selecting a case displays that exact case's details.
- Search selection and selected-case detail remain consistent when the list changes.
- Status updates affect only the selected case.
- Empty notes cannot be submitted; adding a note clears the editor and updates the correct case.
- Assignment updates affect only the chosen case.
- Session-only state is clearly disclosed and never described as saved.

### Reports and settings
- Export is unavailable before a successful run and exports the latest run after success.
- Display preferences change the intended UI property.
- Notification preferences are clearly marked as local preview settings while delivery is not connected.
- No setting implies authentication, authorization or security controls that do not exist.

## Release-blocking defect classes
- Dead, mislabelled or wrong-target controls.
- Click/keyboard actions that trigger a neighboring or unrelated action.
- Stale state shown as if it belongs to a newly selected file, client, period or run.
- Double-submit, duplicate mutation or race condition.
- Silent error, false success, misleading loading state or inaccessible error.
- Cross-tenant data exposure or unauthorized export.
- Session-only data represented as durable/persisted.
- Keyboard trap, missing accessible name, invisible focus or unusable mobile layout.

## Test strategy
- Keep TypeScript strict checking and production build in CI.
- Add component/integration tests for user-visible interactions before expanding functionality.
- Chromium browser smoke tests now exercise desktop navigation/client filtering, phone-width mobile navigation, keyboard-only exception-note submission, and a real browser CSV download after a synthetic reconciliation. Vitest/jsdom remains the component-level suite; Chromium coverage does not yet establish Firefox/WebKit compatibility or full assistive-technology conformance.
- Use synthetic fixtures only.
- Test both success and failure paths, including slow/offline API responses and repeated clicks.
- Test keyboard-only use and narrow mobile viewport.
- Do not treat a successful build as proof that controls work.
- Record the test result and known limitations in the implementation baseline and pull request.

## Current audit findings (2026-12-09)
- Navigation, client search/status filtering, exception search/status/notes, team assignment, settings preview toggles, file selection, CSV downloads, reconciliation preview, pagination and report export have visible handlers or native control behavior in the current source.
- Several controls are deliberately disabled with explanatory titles because their backend capability is not implemented (workspace switch, notifications, client creation).
- The sidebar safety card toggles the demo safety notice; it is not a help centre. Its action is labelled with the current state (show/hide safety notice).
- The overview period is a static “November 2026 · Demo period” informational label, not an interactive filter. It must remain informational until period-specific data exists.
- The profile row is informational in demo mode; no profile menu is implied or offered. A decorative three-dot affordance was removed.
- Automated frontend interaction coverage includes navigation and keyboard activation, client search/filter composition, exception search/status/note persistence, keyboard-only note submission, team assignment, settings toggles, disabled controls, reconciliation success/error/reset, result pagination, stale-result invalidation after file replacement, and report CSV export encoding/formula neutralization. Search fields, review-note editor and file pickers expose explicit accessible names. Playwright adds Chromium checks for desktop/mobile navigation, keyboard review, and a browser download. CI runs `npm audit --audit-level=moderate`; the verified dependency tree currently reports zero vulnerabilities. `package-lock.json` is committed and CI uses `npm ci` for reproducible installs. A successful TypeScript/Vite build alone does not verify browser behavior.


## CI maintenance (2026-12-09)
- GitHub Actions checkout, setup-node and setup-python now use current Node 24-compatible major releases, removing the prior Node.js 20 deprecation warning.
- Backend tests now install `httpx2` for Starlette's TestClient instead of deprecated plain `httpx` integration. The previous Starlette deprecation warning is resolved.
- Verification after these changes: frontend interaction tests, production build, Chromium browser tests and backend tests all pass; npm audit reports zero vulnerabilities.


## Download and accessible-name hardening (2026-12-09)
- Centralized CSV download handling for the template, synthetic samples, reconciliation export and report export. The helper appends a temporary anchor, triggers the download, removes the anchor, and delays object-URL revocation by one second to avoid revoking the URL before the browser has begun consuming it.
- Added explicit accessible names to client search, exception search, review-note editor and both file pickers.
- Download helper has focused tests for filename, CSV MIME type, click initiation and delayed URL revocation.


## Reconciliation decision-trace visibility (2026-12-09)
- The reconciliation results table now displays the per-result rule identifier and, when required, the manual-review reason.
- The downloadable reconciliation workpaper includes rule ID, manual-review flag and review reason as separate columns so the exported explanation matches the on-screen result.
- Component tests verify both the exact-match rule ID and a partial-match review reason. This is display/traceability support only; it does not imply the rule is CA-approved.

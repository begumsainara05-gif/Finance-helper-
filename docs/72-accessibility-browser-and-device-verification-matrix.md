# Accessibility, Browser and Device Verification Matrix

Status: manual QA plan; no physical-device sign-off is implied by this document.
Scope: Finance Helper v0.1 responsive web application. Use synthetic data only.

## Test environment record

For every test session record: exact commit SHA, browser and version, OS and version, device/model, viewport dimensions, zoom/text scaling, assistive technology, test date, tester and result. Do not record customer or taxpayer information.

## Required matrix

| Surface | Required checks | Evidence |
|---|---|---|
| Narrow Android viewport | No horizontal page overflow; forms, tables, navigation and dialogs remain usable; touch targets are operable | Screenshot plus issue list |
| Android Chrome | Login/session expiry, route transitions, upload validation, filters, pagination, export and error states | Browser/version and test report |
| Desktop Chrome/Edge/Firefox | Responsive breakpoints, keyboard navigation, table behavior, dialogs and downloads | Browser matrix |
| Keyboard-only | Logical tab order, visible focus, no keyboard trap, Escape closes dismissible dialogs, focus returns to trigger | Step-by-step recording |
| Screen reader | Names/roles/states announced; form errors associated with fields; dynamic status changes announced; headings/landmarks meaningful | TalkBack and desktop screen-reader notes |
| Contrast and text scaling | Text, focus indicators and controls remain perceivable at supported scaling; color is not the only status signal | Contrast report and screenshots |
| Authentication | Loading, callback error, expired session, logout, revoked token and reauthentication | Synthetic account test record |
| Data workflows | Empty/loading/error/success states for clients, imports, reconciliation, exceptions and reports | Per-workflow checklist |
| Resilience | Slow network, offline interruption, retry, duplicate click and stale response behavior | Reproduction notes |

## Acceptance criteria

- All interactive functionality is reachable and operable without a pointer.
- Focus is visible and remains predictable after navigation, modal open/close and errors.
- Inputs have programmatic labels; errors identify the field and correction needed.
- Dynamic updates are announced without forcing unexpected focus movement.
- Text and controls meet the team's adopted WCAG 2.2 AA target; document exceptions and remediation rather than claiming conformance without measurement.
- No critical workflow depends only on color, hover, drag or precise pointer movement.
- Layout works at 320 CSS px width and at 200% zoom without loss of core content or functionality, except where a two-dimensional data view genuinely requires scrolling and has an accessible alternative.
- All supported browser/device combinations pass the core journey: authenticate, select organization, view clients, validate synthetic CSV, inspect reconciliation results, review exception, export report and sign out.

## Defect severity

- Blocker: keyboard/screen-reader user cannot complete a core task, sensitive data is exposed, or a workflow is unusable on a supported device.
- High: core workflow fails or content/control is inaccessible without a reasonable workaround.
- Medium: substantial friction or partial information loss.
- Low: cosmetic or minor usability issue.

## Sign-off

Tester: ____________________  Date: ____________________

Commit SHA: ____________________  Device/browser matrix: ____________________

Open blocker/high defects: ____________________

Accessibility reviewer: ____________________

Release owner decision: [ ] Pass  [ ] Conditional  [ ] Fail

CI browser smoke tests are not a substitute for this manual device and assistive-technology verification.

# Manual Accessibility and Device QA Record

**Status: TEST PLAN — NOT EXECUTED.** Automated semantic tests do not establish accessibility conformance. Use fabricated data only. Never mark a check PASS without recording device/browser/assistive-technology versions, tester and evidence.

## Test environment
- Date/time and timezone:
- Build commit SHA and environment:
- Device, OS, screen dimensions and scaling:
- Browser/version:
- Screen reader/version (desktop and Android TalkBack):
- Input method:
- Tester and redacted evidence location:

## Keyboard-only review
- [ ] Skip link is first meaningful focus target and moves focus to main workspace.
- [ ] Header, named navigation and main landmarks are distinguishable.
- [ ] Active navigation state is announced.
- [ ] Focus indicator is visible and not hidden by sticky content.
- [ ] Focus order follows task order; no keyboard traps.
- [ ] Buttons, links, fields, tables, dialogs and menus work without a pointer.
- [ ] Dialog focus is managed, Escape closes where expected, and focus returns to trigger.
- [ ] Errors, disabled/loading states and status changes are distinguishable.
- [ ] No essential action depends only on hover, color, drag or complex gestures.

## Screen-reader review
- [ ] Page title and primary heading identify the current view.
- [ ] Landmarks expose appropriate page regions.
- [ ] Every interactive control has a unique accessible name.
- [ ] Required fields, format instructions and validation errors are announced.
- [ ] Upload, import, reconciliation, save and failure status changes are announced.
- [ ] Tables expose header/cell relationships and row context.
- [ ] Empty states, result counts and permission errors are announced.
- [ ] Decorative icons are ignored; meaningful icons have accessible text.
- [ ] No duplicate, misleading or unexplained announcements.

## Visual and responsive review
- [ ] Text contrast measured against WCAG 2.2 AA targets; record actual ratios.
- [ ] Controls and focus indicators have sufficient non-text contrast.
- [ ] Information is not conveyed by color alone.
- [ ] Text zoom to 200% and browser zoom to 200%/400% reviewed.
- [ ] Reflow at 320 CSS px without loss of content/functionality, except inherently two-dimensional data tables.
- [ ] Android portrait and landscape layouts reviewed.
- [ ] Touch targets are operable and do not overlap.
- [ ] Reduced-motion preference respected.
- [ ] All themes preserve contrast and visible states.

## Critical workflow review (synthetic records only)
- [ ] Sign-in/sign-out feedback is understandable and does not expose credentials.
- [ ] Organization switching never shows stale tenant data.
- [ ] Client search, filters, create/archive controls are operable.
- [ ] File selection, upload progress, validation and import results are announced.
- [ ] Reconciliation categories are understandable without color.
- [ ] Exception assignment, comments and status changes provide feedback.
- [ ] Audit history and exports are accessible and tenant-scoped.
- [ ] Expired session, permission denial, network error and empty state are distinguishable.
- [ ] Mobile menus and horizontal actions are not clipped.

## Defect severity and sign-off
Blocker: critical workflow impossible or user trapped. High: essential control/content inaccessible or status/error not announced. Medium: substantial friction with workaround. Low: minor inconsistency.

Release requires no open blocker/high defects and documented disposition for medium defects.
- Tester:
- Independent accessibility reviewer:
- Device/browser/AT versions:
- Defects and evidence:
- Retest commit/date:
- Decision: PASS / CONDITIONAL / FAIL
- Evidence URL:

**Current state: not executed.**
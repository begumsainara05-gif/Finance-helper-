# Premium Authentication Experience — UI Specification

- Status: **Design specification only; no authentication UI is implemented by this document**
- Date: 2026-12-10
- Applies to: Sign in, Create account, Forgot password, email verification and organization invitation acceptance
- Visual source: approved Finance Helper cream-and-cocoa palette

## Visual system

Use the existing approved premium palette exactly:

| Token | Value | Intended use |
|---|---|---|
| Page background | `#F6F2EA` | Main canvas |
| Card / elevated surface | `#FCFBF9` | Authentication panel and input surfaces |
| Header / secondary surface | `#EAE2D6` | Brand strip, subtle secondary panels |
| Border | `#E2D9C8` | Input and card outlines |
| Primary action | `#2C241E` | Main buttons and primary emphasis |
| Primary hover | `#3E332B` | Hover/pressed state |
| Gold accent | `#C8A256` | Small highlights, focus accents and restrained status details |
| Main text | `#231D19` | Headings and body text |

Do not introduce a generic blue/purple auth theme. Gold is an accent, not a large background fill. Maintain sufficient text and control contrast; if a color combination fails WCAG contrast checks, adjust the foreground/background pairing rather than sacrificing readability.

## Layout direction

- Mobile-first, especially narrow Android screens: one centered card with comfortable side padding and no horizontal scrolling.
- Desktop: a restrained two-column composition may use a brand/editorial panel beside the authentication card. Keep the form visually dominant and avoid oversized decorative graphics.
- Use a quiet warm background, subtle borders and restrained shadows. Avoid excessive gradients, glassmorphism, glowing effects or crowded feature lists.
- Brand mark and Finance Helper wordmark sit above the form. Do not invent a final logo asset in code; use the approved logo when it exists.
- Keep typography clear and consistent with the main application. Use generous spacing and consistent input/button heights.

## Screen behavior

### Sign in
- Heading: “Welcome back”
- Email field and password field with accessible labels.
- Primary “Sign in” action.
- “Continue with Google” using the official provider identity button/branding rules after a provider is selected and integration is implemented.
- “Forgot password?” link.
- “Create account” link.
- Generic authentication errors that do not reveal whether an email is registered.

### Create account
- Email and password fields, clear password requirements and confirmation only if the chosen provider requires it.
- Explain that email verification is required before workspace access.
- “Create account” primary action and link back to sign in.
- Do not claim an account was created or an email was sent until the provider confirms success.

### Password recovery and verification
- Recovery screen uses a non-enumerating confirmation message.
- Verification screen shows pending, success, expired and resend states based on actual provider responses.
- Never ask the user to share passwords or one-time codes with support.

## Interaction and accessibility requirements

- Every input has a programmatic label; placeholders are not labels.
- Keyboard navigation, visible focus, semantic buttons/links and screen-reader announcements are required.
- Password visibility toggle must be keyboard accessible and announce its state.
- Disable duplicate submission while a request is pending; show a clear loading state and recoverable error state.
- Preserve user-entered email after recoverable errors, but never persist passwords or tokens in browser storage.
- Respect reduced-motion settings. Motion is subtle and never blocks input.
- Validate responsive layout at 320 px width and common Android viewport sizes.
- Test contrast for normal text, large text, borders, focus indicators and disabled controls.

## Trust and security copy

- Use precise, factual language such as “Sign in to your Finance Helper workspace.”
- Do not claim “bank-grade security”, “fully encrypted”, “100% secure”, or production readiness without a verified technical and legal basis.
- Explain that organization access is controlled by membership and role permissions only after those controls are actually implemented.
- A login screen is not a security boundary. Protected APIs must independently verify identity, internal-user mapping, active organization membership, role and tenant scope.

## Implementation gate

This is a design contract, not a functional page. Build and wire the screen only after:
1. An identity provider is selected following region, pricing, security and operational review.
2. The backend resolves verified issuer+subject to an internal user.
3. Active organization membership and role checks are implemented and tested.
4. Session, refresh, logout, recovery and verification flows are implemented.
5. Every persistent data, export and file endpoint is protected.
6. The UI is connected to real provider responses and tested; no fake-success form is acceptable.

Until these gates pass, keep the existing app clearly marked as development-only and synthetic-data-only.

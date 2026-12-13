# Frontend Persistent Workflow Integration (Development POC)

The React workspace now offers two distinct execution paths:

1. **Preview** — retains the existing non-persistent CSV validation and reconciliation preview.
2. **Save imports and run reconciliation** — uses the tenant-authorized PostgreSQL import and reconciliation APIs and displays server-backed import/run history.

## OIDC session configuration

The browser uses provider-neutral Authorization Code + PKCE. Configure these Vite build-time variables for the frontend:

- `VITE_FINANCE_HELPER_OIDC_ISSUER`: exact OIDC issuer value used by the backend verifier.
- `VITE_FINANCE_HELPER_OIDC_CLIENT_ID`: public OIDC client ID.
- `VITE_FINANCE_HELPER_OIDC_AUDIENCE`: optional API audience requested from providers that support an `audience` authorization parameter.
- `VITE_FINANCE_HELPER_OIDC_REDIRECT_URI`: exact registered redirect URI; defaults to the app origin.

The OIDC provider must allow the application origin for authorization-code token exchange (CORS) and register the exact redirect URI. Configure the backend with the matching `FINANCE_HELPER_AUTH_ISSUER`, `FINANCE_HELPER_AUTH_AUDIENCE` and `FINANCE_HELPER_AUTH_JWKS_URL`. The access token is held in React memory only and is not written to localStorage or sessionStorage. The app's Sign out control clears only the local in-memory session; it does not terminate the identity-provider session. Session refresh requires signing in again. Only the short-lived PKCE verifier and OAuth state are stored in sessionStorage for the redirect round trip and removed before token exchange.

The app verifies the returned access token through `GET /api/v1/auth/session` before marking the session connected. The app now discovers active organizations through the verified identity and lets the user select one; the selected organization ID is still only a target selector, never proof of authorization. The backend remains the authority for user mapping, organization membership and role permissions.

## Organization and client selection

The development UI accepts an organization UUID after sign-in. It is sent only as `X-Organization-ID`; it is not treated as proof of access. The backend checks active membership and required permission on every request. The client dropdown is populated from `GET /api/v1/clients` and filters to active clients.

## Persistent workflow

- Both CSV files are uploaded to `POST /api/v1/imports` using a content-derived idempotency key.
- If either import has invalid rows or fails, the UI stops before creating a reconciliation run and shows the validation error.
- A deterministic run idempotency key is derived from the client and the two persisted import IDs.
- The UI creates the run, fetches its saved detail and maps the persisted source-row lineage into the existing result table.
- Import and run history are loaded from tenant-scoped history endpoints and refreshed after a successful or failed attempt.
- The existing preview mode remains separate and is still labelled as not saved. The authenticated Reports screen now reads saved reconciliation run summaries, paginated result detail and append-only audit events; CSV exports preserve source-row lineage and apply spreadsheet-formula safety.

## Security and limitations

No bearer token is bundled into frontend environment variables or saved in browser storage. The frontend does not accept arbitrary token input. OIDC configuration is public-client configuration only; do not place a client secret in Vite variables. The organization UUID is a selector, never an authorization claim.

This remains a development-only POC. The backend endpoints return 503 outside explicit development mode, and the database schema is experimental. The product still lacks production account provisioning, organization discovery UX, secure original-file storage/quarantine, production migrations, backups/restore, CA-reviewed GST logic and deployment. Use synthetic data only.

# Finance Helper — CA Reconciliation Operations Platform

**India-first · v0.1 development prototype · Not production-ready**

Finance Helper is an India-first workspace prototype for CA practices. It focuses on supported CSV import, explainable reconciliation, exception review, client workspaces, assignments, audit history and practice reporting. Native GST portal export formats and tax-specific conclusions require qualified CA review and are not claimed.

## Current implementation

The `main` branch contains a React + TypeScript + Vite frontend and a FastAPI backend. The current implementation includes:

- Organization sign-in foundation using OIDC Authorization Code + PKCE, with access tokens held in application memory.
- Server-side token verification, organization discovery, active membership checks and role-based authorization foundations.
- PostgreSQL schema, transaction-pool and tenant-isolation proof-of-concept work.
- Tenant-scoped development APIs for clients, imports, reconciliation runs, exceptions, comments, assignments and audit history.
- Persistent-workflow UI for Reconciliation, Clients, Exceptions, Reports and the organization Overview.
- Bounded standard-CSV validation, source-row lineage, idempotency, safe CSV exports and explicit loading/error states.
- Automated backend, PostgreSQL integration, frontend interaction, build and browser-smoke checks.

These are development proof-of-concept capabilities, not a production service. The protected persistence routes are deliberately disabled unless `FINANCE_HELPER_ENV=development` is explicitly set. They are intended for synthetic fixtures only.

## Safety boundary — read before using

**Do not upload real taxpayer, client, bank, payroll or other confidential financial data.** Use only the fabricated samples committed in `samples/` or data you create specifically for testing.

The current implementation does not provide a production-approved identity provider, managed database, private file-storage/quarantine and malware-scanning pipeline, tested production backup/restore, CA-reviewed GST mapping/rules, legal/privacy sign-off, incident response or production monitoring. No production customer onboarding or public deployment is authorized by this prototype.

Finance Helper does not file GST returns, determine ITC eligibility, execute payments, contact suppliers or make autonomous tax decisions. Reconciliation output is a review workpaper, not tax advice or a legal conclusion.

## Documentation

Start with the [documentation index](docs/README.md). Important engineering documents include the [MVP scope](docs/03-v0.1-mvp-scope.md), [security and privacy requirements](docs/09-security-privacy-and-compliance.md), [authentication/database decision](docs/17-auth-database-architecture-decision.md), [tenant-safety plan](docs/19-postgresql-schema-and-tenant-safety-plan.md), [provider evaluation](docs/20-provider-evaluation-and-synthetic-poc.md), and [current development/release-gate matrix](docs/48-current-development-status-and-release-gates.md).

## Preview on a phone with GitHub Codespaces

The repository includes a Codespaces setup that installs frontend and Python dependencies, starts FastAPI and Vite, and exposes the website preview.

1. Open the [Finance Helper Codespace setup](https://github.com/codespaces/new?repo=begumsainara05-gif%2FFinance-helper-&ref=main) while signed in to the GitHub account with repository access.
2. Create the Codespace and wait for setup to finish.
3. The website preview should open when port 5173 is ready. If it does not, open the **Ports** tab and open **5173 — Finance Helper website**.
4. Keep the Codespace running while previewing. Stop it when finished to conserve the free usage allowance.

The `main` branch is the preview baseline. Sign-in and persistent workflow demonstrations require matching OIDC and PostgreSQL development configuration; without those settings, use the clearly labelled synthetic preview mode. Sign-in and persistent workflow demonstrations require matching OIDC and PostgreSQL development configuration; without those settings, use the clearly labelled synthetic preview mode.

## Synthetic reconciliation walkthrough

1. Open **Reconciliation**.
2. Download the fabricated GSTR-2B and purchase-register samples.
3. Select the matching CSV files and review the selected file details.
4. Run the preview workflow, or use persistent mode only in a configured development environment.
5. Review exact, partial, duplicate-candidate and missing classifications, along with source-row lineage.
6. Open **Exceptions** to review differences, comments, status and assignment workflows.
7. Open **Reports** to inspect saved run history and export a traceable workpaper.

The fixtures are designed to exercise representative matching and discrepancy outcomes. They are not valid taxpayer records and must remain synthetic.

## Run locally

Requirements: Node.js 20+, npm, and Python 3.12+.

Frontend:

```bash
npm install
npm run dev
npm run build
```

Backend:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
FINANCE_HELPER_ENV=development uvicorn backend.app.main:app --reload
```

On Windows, activate with `.venv\\Scripts\\activate`, then set `$env:FINANCE_HELPER_ENV="development"` in PowerShell before starting Uvicorn. Development API docs are available at `http://127.0.0.1:8000/api/docs`; health check at `http://127.0.0.1:8000/api/v1/health`.

Persistent API routes additionally require the documented PostgreSQL and identity-provider development configuration. Do not add production credentials to the repository, frontend environment variables or Codespaces files.

## Product guardrails

- v0.1 is focused on explainable reconciliation and human-reviewed exception management.
- Automated GST filing, AI agents, payment execution/holds, banking integrations and outbound supplier messaging are excluded.
- Human review and explicit authorization remain required for consequential actions.
- The backend is the authority for identity, membership, permissions, tenant scope, validation and persistence.
- Use synthetic data in prototypes and test environments; never commit customer records, credentials or secrets.
- No production deployment, provider selection or real-data processing is implied by a passing CI run.

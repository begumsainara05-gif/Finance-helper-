# Finance Helper — CA Reconciliation Operations Platform

**India-first · v0.1 implementation in progress · Development prototype**

Finance Helper is an India-first CA-practice workspace prototype. Its current import workflow accepts a documented standard CSV template for development preview; native GST portal export formats still require CA-reviewed schema mapping. The workspace demonstrates reconciliation, discrepancy review, work assignment and reporting.

## Documentation

Start with the [documentation index](docs/README.md). The `docs/` directory contains the product vision, requirements, v0.1 scope, roadmap, UX/UI system, architecture, data model, API strategy, security/privacy requirements, reconciliation-engine specification, deferred AI strategy, QA/release process, business model, decision log, [implementation baseline](docs/15-implementation-baseline.md), [CSV preview API contract](docs/16-import-and-reconciliation-preview.md), [authentication/database architecture decision](docs/17-auth-database-architecture-decision.md), [interaction quality gates](docs/18-interaction-quality-gates.md) and [PostgreSQL schema/tenant-safety plan](docs/19-postgresql-schema-and-tenant-safety-plan.md).

## Try the synthetic reconciliation samples

The Reconciliation screen includes downloads for the standard CSV template and two fabricated sample files. The same fixtures are also available in [`samples/gstr2b-demo.csv`](samples/gstr2b-demo.csv) and [`samples/purchase-register-demo.csv`](samples/purchase-register-demo.csv). They demonstrate exact, partial, missing and duplicate-key outcomes. Do not replace them with real taxpayer data.

## Open the website preview on your phone

The easiest way to view the current interface is GitHub Codespaces. The repository includes a phone-preview setup that installs frontend and Python dependencies, starts FastAPI and Vite, and proxies API calls through the website preview.

1. Open the [Finance Helper Codespace setup](https://github.com/codespaces/new?repo=begumsainara05-gif%2FFinance-helper-&ref=feat%2Fv0.1-foundation) while signed in to the GitHub account that owns or has access to this repository.
2. Tap **Create codespace** and wait for the workspace to finish setting up. The first start can take a few minutes.
3. The website preview should open automatically when port 5173 is ready. If it does not, open the **Ports** tab, find **5173 — Finance Helper website**, and tap its open-in-browser icon.
4. Keep the Codespace running while viewing the preview. Stop it from the Codespaces menu when finished to avoid using its free usage allowance unnecessarily.

If you already created a Codespace before the Python API was added, rebuild its container once from the Command Palette using **Codespaces: Rebuild Container**. This installs the Python feature and backend dependencies before the preview starts.

### Quick reconciliation walkthrough

1. Open **Reconciliation** in the left navigation.
2. Download **Sample GSTR-2B** and **Sample purchase register**.
3. Select each file in its matching upload card.
4. Tap **Validate & reconcile**.
5. Review the staging rows and the exact, partial, duplicate and missing classifications. Use **Export results CSV** for the preview workpaper.
6. Open **Exceptions** to review generated differences, add temporary notes and change review status. Open **Team** to assign the generated cases. These changes remain in app memory while navigating, but reset on refresh.
7. Open **Reports** to see the latest run summary and export its workpaper.

The sample pair is designed to produce one exact match, one partial match, one duplicate candidate, one GSTR-2B-only record and one purchase-only record.

This is a development preview with fabricated data, not a public production deployment.

## Run the frontend locally

Requirements: Node.js 20+ and npm.

```bash
npm install
npm run dev
```

Open the local URL printed by Vite. To verify a production build:

```bash
npm run build
npm run preview
```

## Run the backend API locally

Requirements: Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
FINANCE_HELPER_ENV=development uvicorn backend.app.main:app --reload
```

On Windows, activate with `.venv\\Scripts\\activate`, then set `$env:FINANCE_HELPER_ENV="development"` in PowerShell before starting Uvicorn. API docs: `http://127.0.0.1:8000/api/docs`; health check: `http://127.0.0.1:8000/api/v1/health`.

The API exposes a health check, bounded standard-CSV validation/preview and a stateless reconciliation preview. The Reconciliation screen is connected to these development endpoints through the Vite proxy. The workflow keeps uploaded files and parsed records in request/browser memory only; it has no authentication, tenant isolation, database or durable storage. Preview endpoints are disabled by default and run only when `FINANCE_HELPER_ENV=development` is explicitly set. Use only the downloadable synthetic samples; do not submit real taxpayer data.

## Product guardrails

- Version 0.1 is import-first and focused on explainable reconciliation and exception management.
- Automated GST filing, AI agents, payment holds, banking integrations and supplier messaging are **not included** in v0.1.
- No autonomous tax decisions, filing, payment actions or supplier communications.
- Human review and explicit authorization are required for consequential actions.
- Use synthetic data in prototypes and test environments; never commit customer financial data, credentials or secrets.

## Current status

The repository contains a React + TypeScript + Vite workspace with synthetic dashboard, client, reconciliation-run, exception-review, team-assignment, report-export and settings-preview screens; a FastAPI health endpoint; bounded standard-CSV preview and a stateless conservative reconciliation API; and automated build/test checks. Exception edits, assignments, preferences, and the latest run/report are held in browser memory only; they are not durable records. The overview and report screens use the latest successful preview while it remains in memory, otherwise the dashboard shows clearly labelled illustrative sample figures. The Reconciliation screen is connected to the development API, but the preview does not persist data. Native GST export support, authentication, tenant isolation, secure persistent file processing, database-backed workflows and CA-reviewed tax rules are not implemented. It is **not production-ready**.

## Development sequence

1. Validate the interface and responsive behavior.
2. Confirm native file schemas and reconciliation rules with a qualified CA.
3. Select database, object storage and authentication architecture.
4. Connect the preview UI to the stateless development API.
5. Implement secure persistent imports and durable workflows only after security and privacy gates.

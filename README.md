# Finance Helper — CA Reconciliation Operations Platform

**India-first · v0.1 implementation in progress · Private repository**

Finance Helper is a CA-practice workspace for importing supported GST and purchase-register files, reconciling records, reviewing discrepancies, assigning work and maintaining traceable history.

## Documentation

Start with the [documentation index](docs/README.md). The `docs/` directory contains the product vision, requirements, v0.1 scope, roadmap, UX/UI system, architecture, data model, API strategy, security/privacy requirements, reconciliation-engine specification, deferred AI strategy, QA/release process, business model, decision log and [implementation baseline](docs/15-implementation-baseline.md).

## Run the frontend locally

Requirements: Node.js 20+ and npm.

```bash
npm install
npm run dev
```

Open the local URL printed by Vite. On a phone, you can use GitHub Codespaces: open the repository branch, select **Code → Codespaces → Create codespace**, then run the commands above in its terminal. In the **Ports** tab, open forwarded port 5173 in your browser.

To verify a production build:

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
uvicorn backend.app.main:app --reload
```

On Windows, activate with `.venv\\Scripts\\activate`. API docs: `http://127.0.0.1:8000/api/docs`; health check: `http://127.0.0.1:8000/api/v1/health`.

The current API only exposes a health check. It is not connected to the frontend and has no authentication or database. Do not use it with real taxpayer data.

## Product guardrails

- Version 0.1 is import-first and focused on explainable reconciliation and exception management.
- Automated GST filing, AI agents, payment holds, banking integrations and supplier messaging are **not included** in v0.1.
- No autonomous tax decisions, filing, payment actions or supplier communications.
- Human review and explicit authorization are required for consequential actions.
- Use synthetic data in prototypes and test environments; never commit customer financial data, credentials or secrets.

## Current status

The repository contains the initial React + TypeScript + Vite frontend foundation and a synthetic-data dashboard prototype. It is **not production-ready**: authentication, backend APIs, persistence, secure file processing and reconciliation are not implemented yet. The dashboard's demo figures are fabricated.

## Development sequence

1. Validate the interface and responsive behavior.
2. Confirm supported file schemas and reconciliation rules with a qualified CA.
3. Select backend, database, object storage and authentication architecture.
4. Implement secure import, staging preview and deterministic reconciliation.
5. Complete security, privacy, tenant-isolation and recovery gates before real customer data is used.

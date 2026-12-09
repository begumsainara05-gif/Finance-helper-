#!/usr/bin/env bash
set -euo pipefail

# Explicitly opt into stateless synthetic-data preview endpoints in Codespaces only.
export FINANCE_HELPER_ENV="${FINANCE_HELPER_ENV:-development}"

if ! node -e "fetch('http://127.0.0.1:8000/api/v1/health').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"; then
  if [[ -x ".venv/bin/uvicorn" ]]; then
    nohup .venv/bin/uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 > /tmp/finance-helper-api.log 2>&1 < /dev/null &
  else
    echo "Backend environment is missing. Rebuild the Codespace container to install Python dependencies."
  fi
fi

if ! node -e "fetch('http://127.0.0.1:5173').then(() => process.exit(0)).catch(() => process.exit(1))"; then
  nohup npm run dev -- --host 0.0.0.0 > /tmp/finance-helper-vite.log 2>&1 < /dev/null &
fi

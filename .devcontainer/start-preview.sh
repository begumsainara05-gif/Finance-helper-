#!/usr/bin/env bash
set -euo pipefail

if node -e "fetch('http://127.0.0.1:5173').then(() => process.exit(0)).catch(() => process.exit(1))"; then
  exit 0
fi

nohup npm run dev -- --host 0.0.0.0 > /tmp/finance-helper-vite.log 2>&1 < /dev/null &

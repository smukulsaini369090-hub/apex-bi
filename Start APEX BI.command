#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${REPO_ROOT}"

if ! command -v uv >/dev/null 2>&1; then
  echo "[APEX BI] Missing required tool: uv — install from https://docs.astral.sh/uv/"
  read -r -p "Press Enter to close..." _
  exit 1
fi

if ! command -v node >/dev/null 2>&1; then
  echo "[APEX BI] Missing required tool: Node.js (v20+) — install from https://nodejs.org/"
  read -r -p "Press Enter to close..." _
  exit 1
fi

if [[ ! -d "apps/api/.venv" ]]; then
  echo "[APEX BI] First-time setup: syncing Python dependencies..."
  uv sync --directory apps/api
fi

if [[ ! -d "node_modules" ]]; then
  echo "[APEX BI] First-time setup: installing frontend dependencies..."
  npm install
fi

(
  for _ in $(seq 1 90); do
    if curl -fsS "http://localhost:3000" >/dev/null 2>&1; then
      if command -v open >/dev/null 2>&1; then
        open "http://localhost:3000"
      elif command -v xdg-open >/dev/null 2>&1; then
        xdg-open "http://localhost:3000" >/dev/null 2>&1 || true
      fi
      break
    fi
    sleep 0.5
  done
) &

exec bash "${REPO_ROOT}/scripts/dev.sh" --skip-install

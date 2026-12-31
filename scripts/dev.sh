#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_DIR="${REPO_ROOT}/apps/api"

API_ONLY=false
WEB_ONLY=false
SKIP_INSTALL=false

for arg in "$@"; do
  case "${arg}" in
    --api-only) API_ONLY=true ;;
    --web-only) WEB_ONLY=true ;;
    --skip-install) SKIP_INSTALL=true ;;
    *)
      echo "Unknown option: ${arg}" >&2
      echo "Usage: $0 [--api-only|--web-only] [--skip-install]" >&2
      exit 1
      ;;
  esac
done

if [[ ! -f "${REPO_ROOT}/.env" && -f "${REPO_ROOT}/.env.example" ]]; then
  cp "${REPO_ROOT}/.env.example" "${REPO_ROOT}/.env"
  echo "[APEX BI] Created .env from .env.example"
fi

if [[ "${WEB_ONLY}" == false ]]; then
  command -v uv >/dev/null 2>&1 || { echo "Required command 'uv' not found." >&2; exit 1; }
  if [[ "${SKIP_INSTALL}" == false ]]; then
    echo "[APEX BI] Syncing Python environment with uv..."
    uv sync --directory "${API_DIR}"
  fi
fi

if [[ "${API_ONLY}" == false ]]; then
  command -v node >/dev/null 2>&1 || { echo "Required command 'node' not found." >&2; exit 1; }
  command -v npm >/dev/null 2>&1 || { echo "Required command 'npm' not found." >&2; exit 1; }
  if [[ "${SKIP_INSTALL}" == false && ! -d "${REPO_ROOT}/node_modules" ]]; then
    echo "[APEX BI] Installing workspace npm dependencies..."
    (cd "${REPO_ROOT}" && npm install)
  fi
fi

PIDS=()
cleanup() {
  for pid in "${PIDS[@]:-}"; do
    if [[ -n "${pid}" ]] && kill -0 "${pid}" 2>/dev/null; then
      kill "${pid}" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

if [[ "${WEB_ONLY}" == false ]]; then
  echo "[APEX BI] Starting FastAPI on http://127.0.0.1:8000 ..."
  uv run --directory "${API_DIR}" uvicorn main:app --host 127.0.0.1 --port 8000 --reload &
  PIDS+=("$!")
fi

if [[ "${API_ONLY}" == false ]]; then
  echo "[APEX BI] Starting Next.js 16 on http://127.0.0.1:3000 ..."
  (cd "${REPO_ROOT}" && npm run dev:web) &
  PIDS+=("$!")
fi

wait -n "${PIDS[@]}"

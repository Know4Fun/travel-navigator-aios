#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-/opt/anaconda3/envs/travel-navigator-aios/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="$(command -v python3)"
fi

if [ ! -d "frontend/dist" ]; then
  echo "[dev] Building frontend bundle..."
  (cd frontend && npm install && npm run build)
fi

echo "[dev] Starting Travel Navigator (AIOS) at http://127.0.0.1:8000"
exec "$PYTHON_BIN" -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 --reload

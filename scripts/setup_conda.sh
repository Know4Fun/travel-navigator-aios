#!/usr/bin/env bash
set -euo pipefail

ENV_NAME="travel-navigator-aios"
CONDA_BIN="${CONDA_BIN:-/opt/anaconda3/bin/conda}"

if ! command -v "$CONDA_BIN" >/dev/null 2>&1; then
  CONDA_BIN="$(command -v conda)"
fi

if "$CONDA_BIN" env list | grep -q "^${ENV_NAME}\b"; then
  echo "[setup] Conda env '${ENV_NAME}' already exists."
else
  echo "[setup] Creating Conda env '${ENV_NAME}' (Python 3.11)..."
  "$CONDA_BIN" create -n "${ENV_NAME}" python=3.11 -y
fi

PYTHON_BIN="$(dirname "$(dirname "$CONDA_BIN")")/envs/${ENV_NAME}/bin/python"
PIP_BIN="$(dirname "$(dirname "$CONDA_BIN")")/envs/${ENV_NAME}/bin/pip"

echo "[setup] Installing Python dependencies..."
"$PIP_BIN" install -r requirements.txt

echo "[setup] Installing and building frontend..."
pushd frontend >/dev/null
npm install
npm run build
popd >/dev/null

echo "[setup] Done! Activate with: conda activate ${ENV_NAME}"

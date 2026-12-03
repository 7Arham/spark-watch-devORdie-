#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

VENV_PY="$ROOT_DIR/.venv/bin/python"
REQ_FILE="${1:-requirements.txt}"

export HOME="${HOME:-/tmp}"

has_core_deps() {
  [ -x "$VENV_PY" ] && "$VENV_PY" -c "import fastapi, uvicorn, sqlalchemy, alembic, sklearn, jinja2, python_multipart, websockets" >/dev/null 2>&1
}

if has_core_deps; then
  if [ "$REQ_FILE" = "requirements-dev.txt" ]; then
    if "$VENV_PY" -c "import pytest, httpx" >/dev/null 2>&1; then
      exit 0
    fi
  else
    exit 0
  fi
fi

export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
  echo "[spark-watch] Installing uv package manager..."
  curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

if [ ! -x "$VENV_PY" ]; then
  echo "[spark-watch] Creating Python virtual environment..."
  if command -v python3 >/dev/null 2>&1; then
    uv venv --python "$(command -v python3)" "$ROOT_DIR/.venv" >/dev/null
  else
    uv venv --python 3.12 "$ROOT_DIR/.venv" >/dev/null
  fi
fi

echo "[spark-watch] Installing Python dependencies from $REQ_FILE..."
uv pip install --python "$VENV_PY" -r "$ROOT_DIR/$REQ_FILE" >/dev/null

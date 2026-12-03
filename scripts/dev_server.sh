#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export SPARK_ALLOW_IFRAME="${SPARK_ALLOW_IFRAME:-1}"
exec python3 "$ROOT_DIR/scripts/dev_bootstrap.py" "$@"

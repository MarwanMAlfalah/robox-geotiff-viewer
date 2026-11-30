#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [[ "${1:-}" == "--setup" || ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
if [[ "${1:-}" == "--setup" ]]; then
  exit 0
fi
if [[ "${1:-}" == "--official" ]]; then
  # Reuse the sample when this Codespace has already imported it.
  if ! .venv/bin/python -c 'from app.main import datasets; raise SystemExit(not any(row["name"] == "111.tif" for row in datasets()))'; then
    .venv/bin/python scripts/yandex_data.py import "/elevation/111.tif"
  fi
elif [[ -n "${1:-}" ]]; then
  printf 'Usage: bash scripts/codespace-demo.sh [--setup|--official]\n' >&2
  exit 2
fi

exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

#!/usr/bin/env bash
# Dev mode: FastAPI on :8000 (auto-reload) + Vite on :5173 (proxies /api). Ctrl+C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-.venv/bin/python}
[ -x "$PY" ] || PY=python3
"$PY" -m uvicorn server:app --reload --port 8000 &
API=$!
trap 'kill $API 2>/dev/null' EXIT
cd frontend
[ -d node_modules ] || npm install
npm run dev

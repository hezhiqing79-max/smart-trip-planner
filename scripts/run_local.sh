#!/usr/bin/env bash
# Run all services without Docker (development). Requires: pip install -r services/*/requirements.txt
# Usage: bash scripts/run_local.sh   (Ctrl+C to stop)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python}"
export DATA_URL=http://127.0.0.1:8002 AUTH_URL=http://127.0.0.1:8001 PLANNER_URL=http://127.0.0.1:8003 \
       GEO_URL=http://127.0.0.1:8004 WEATHER_URL=http://127.0.0.1:8005
export DB_PATH="$ROOT/.local/trips.db" CACHE_DIR="$ROOT/.local/geo-cache"
export GEO_OFFLINE="${OFFLINE:-0}" WEATHER_OFFLINE="${OFFLINE:-0}"
mkdir -p "$ROOT/.local"
pids=()
start() { (cd "$ROOT/services/$1" && exec "$PY" -m uvicorn app.main:app --port "$2" --log-level warning) & pids+=($!); }
trap 'kill "${pids[@]}" 2>/dev/null' EXIT
start data-store 8002; start logic-auth 8001; start logic-planner 8003
start adapter-geo 8004; start adapter-weather 8005; start process-trip 8000
echo "Smart Trip Planner running on http://localhost:8000 (docs: /docs)"
wait

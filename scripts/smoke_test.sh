#!/usr/bin/env bash
# End-to-end check of both orchestration scenarios against a running stack.
set -euo pipefail
# PYTHON overrides the interpreter (e.g. PYTHON=.venv/Scripts/python on Windows).
PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null || PY=python
CLI="$PY cli/tripcli.py"
USER_NAME="smoke$RANDOM"

$CLI health
$CLI register "$USER_NAME" --password "smoke-pass-1"
$CLI login "$USER_NAME" --password "smoke-pass-1"
$CLI plan Trento --days 3 --interests culture nature
ID=$($CLI list | head -1 | sed -E 's/^#([0-9]+).*/\1/')
$CLI show "$ID"
$CLI refresh "$ID"
$CLI delete "$ID"
echo "SMOKE TEST PASSED"

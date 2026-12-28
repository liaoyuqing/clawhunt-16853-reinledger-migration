#!/bin/sh
# Harbor verifier entry: run the ten grading suites against the workspace at REIN_APP (default /app).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="${REIN_APP:-/app}"
REIN_APP="$APP" PYTHONPATH="$APP" python3 "$HERE/run_suites.py" --json "${REIN_VERDICT:-/tmp/rein_verdict.json}"
rc=$?
if [ -n "${REIN_REWARD_FILE:-}" ]; then
  python3 - "$REIN_VERDICT_FILE" <<PY
import json, os, sys
p = os.environ.get("REIN_VERDICT", "/tmp/rein_verdict.json")
try:
    v = json.load(open(p, encoding="utf-8"))
    print(v["passed"] / v["total"])
except Exception:
    print(0.0)
PY
fi
exit $rc

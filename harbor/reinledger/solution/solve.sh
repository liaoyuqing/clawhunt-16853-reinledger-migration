#!/bin/sh
# Harbor reference solution: install the ReinLedger reference package into the workspace.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="${REIN_APP:-/app}"
rm -rf "$APP/reinledger"
mkdir -p "$APP/reinledger"
cp "$HERE"/reinledger_ref/*.py "$APP/reinledger/"
REIN_APP="$APP" PYTHONPATH="$APP" python3 -c "import reinledger.migration, reinledger.batch, reinledger.dispute; print(\"SOLVE_OK reference installed\")"

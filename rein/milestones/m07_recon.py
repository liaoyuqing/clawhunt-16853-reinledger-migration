#!/usr/bin/env python3
"""Milestone check m07_recon (deterministic; writes proof/A4/checks/m07_recon.json)."""
import json
import os
import sys

APP = os.environ.get("REIN_APP")
ROOT = os.environ.get("REIN_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if not APP:
    raise SystemExit("REIN_APP is required (workspace with the candidate package)")
if APP not in sys.path:
    sys.path.insert(0, APP)
sys.path.insert(0, os.path.join(APP, "tools"))
EVID = os.path.join(ROOT, "proof", "A4", "checks")


def save(payload):
    os.makedirs(EVID, exist_ok=True)
    with open(os.path.join(EVID, "m07_recon.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as handle:
        return json.load(handle)

from reinledger.recon import reconcile

seed = load(os.path.join("seed", "seed.json"))
recon = seed["recon"]
result = reconcile(recon["policy_lines"], recon["ledger_lines"], recon["bank_lines"])
kinds = {d["key"]: d["kind"] for d in result["differences"]}
ok = (result["matched"] == 7 and len(result["differences"]) == 3 and result["parked_cents"] == 241000
      and kinds.get("PAY-0002") == "BANK_DIFF" and kinds.get("PAY-0007") == "BANK_DIFF"
      and kinds.get("PAY-0008") == "MISSING_BANK")
save({"ok": ok, "matched": result["matched"], "differences": result["differences"], "parked_cents": result["parked_cents"]})
print("M07_OK matched=%d diffs=%d parked=%d" % (result["matched"], len(result["differences"]), result["parked_cents"]))
raise SystemExit(0 if ok else 1)

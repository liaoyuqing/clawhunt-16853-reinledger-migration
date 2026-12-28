#!/usr/bin/env python3
"""Milestone check m05_recovery (deterministic; writes proof/A4/checks/m05_recovery.json)."""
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
    with open(os.path.join(EVID, "m05_recovery.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as handle:
        return json.load(handle)

from reinledger.share import claim_recovery

seed = load(os.path.join("seed", "seed.json"))
legacy = load(os.path.join("legacy", "chain_kv.json"))
final = {}
for item in seed["treaties"]:
    final[item["treaty_id"]] = item["clause"]
rec_by_claim = {r["claim_id"]: r for r in seed["recoveries"]}
computed = {}
matched = 0
for claim in seed["claims"]:
    amount = claim_recovery(claim["loss_cents"], final[claim["treaty_id"]])
    computed[claim["claim_id"]] = amount
    if amount == rec_by_claim[claim["claim_id"]]["amount_cents"]:
        matched += 1
confirmed = sum(v["amount_cents"] for v in seed["vouchers"] if v["status"] == "CONFIRMED")
ok = (matched == 10 and confirmed == legacy["meta"]["voucher_confirmed_total_cents"] == 9245800
      and len(seed["vouchers"]) == 13)
save({"ok": ok, "recoveries": len(computed), "matched": matched, "voucher_confirmed_total_cents": confirmed,
      "vouchers": len(seed["vouchers"]), "computed": computed})
print("M05_OK recoveries=%d matched=%d vouchers=%d confirmed_total=%d" % (len(computed), matched, len(seed["vouchers"]), confirmed))
raise SystemExit(0 if ok else 1)

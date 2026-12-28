#!/usr/bin/env python3
"""Milestone check m06_net (deterministic; writes proof/A4/checks/m06_net.json)."""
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
    with open(os.path.join(EVID, "m06_net.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as handle:
        return json.load(handle)

from reinledger.net import net_recovery

seed = load(os.path.join("seed", "seed.json"))
matched = 0
details = []
for item in seed["nets"]:
    got = net_recovery(item["recovery_cents"], item["arrears_cents"], item["deposit_cents"], item["fee_bps"])
    good = (got["fee_cents"] == item["fee_cents"] and got["net_cents"] == item["net_cents"]
            and got["direction"] == item["direction"])
    matched += 1 if good else 0
    details.append({"treaty_id": item["treaty_id"], "net_cents": got["net_cents"], "direction": got["direction"], "good": good})
payable = net_recovery(100000, 60000, 50000, 0)
nil = net_recovery(100000, 60000, 40000, 0)
ok = (matched == 4 and payable["direction"] == "PAYABLE" and payable["net_cents"] == -10000
      and nil["direction"] == "NIL" and nil["net_cents"] == 0)
save({"ok": ok, "nets": len(seed["nets"]), "matched": matched, "details": details,
      "payable_cents": payable["net_cents"], "nil_direction": nil["direction"]})
print("M06_OK nets=%d matched=%d payable_ok=%s nil_ok=%s" % (len(seed["nets"]), matched, payable["direction"] == "PAYABLE", nil["direction"] == "NIL"))
raise SystemExit(0 if ok else 1)

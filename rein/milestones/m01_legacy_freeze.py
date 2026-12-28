#!/usr/bin/env python3
"""Milestone check m01_legacy_freeze (deterministic; writes proof/A4/checks/m01_legacy_freeze.json)."""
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
    with open(os.path.join(EVID, "m01_legacy_freeze.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as handle:
        return json.load(handle)

from reinlib import canonical_hash

legacy = load(os.path.join("legacy", "chain_kv.json"))
seed = load(os.path.join("seed", "seed.json"))
prev = "GENESIS"
chain_ok = True
for entry in legacy["entries"]:
    body = {"address": entry["address"], "seq": entry["seq"], "payload": entry["payload"],
            "prev_hash": entry["prev_hash"], "state_type": entry["state_type"]}
    if entry["prev_hash"] != prev or entry["state_hash"] != canonical_hash(body):
        chain_ok = False
    prev = entry["state_hash"]
merkle_ok = legacy["meta"]["merkle_root"] == canonical_hash([e["state_hash"] for e in legacy["entries"]])
ok = chain_ok and merkle_ok and len(legacy["txs"]) == 55 and len(legacy["entries"]) == 55 and seed["seed"] == 20261228
payload = {"ok": ok, "txs": len(legacy["txs"]), "entries": len(legacy["entries"]), "chain_ok": chain_ok,
           "merkle_ok": merkle_ok, "seed": seed["seed"], "legacy_hash": canonical_hash(legacy),
           "seed_hash": canonical_hash(seed), "merkle_root": legacy["meta"]["merkle_root"]}
save(payload)
print("M01_OK txs=%d entries=%d chain_ok=%s merkle_ok=%s legacy_hash=%s" % (len(legacy["txs"]), len(legacy["entries"]), chain_ok, merkle_ok, canonical_hash(legacy)[:16]))
raise SystemExit(0 if ok else 1)

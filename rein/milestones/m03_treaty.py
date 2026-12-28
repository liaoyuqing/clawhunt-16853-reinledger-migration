#!/usr/bin/env python3
"""Milestone check m03_treaty (deterministic; writes proof/A4/checks/m03_treaty.json)."""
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
    with open(os.path.join(EVID, "m03_treaty.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as handle:
        return json.load(handle)

from reinledger import ReinError
from reinledger.treaty import TreatyBook

seed = load(os.path.join("seed", "seed.json"))
book = TreatyBook()
for item in seed["treaties"]:
    book.freeze(item["treaty_id"], item["version"], item["clause"])
versions = {tid: book.versions(tid) for tid in sorted(set(t["treaty_id"] for t in seed["treaties"]))}
expected = {"T-0001": [1, 2], "T-0002": [1, 2, 3], "T-0003": [1], "T-0004": [1, 2]}
first_ok = book.get("T-0001", 1)["clause"] == {"share_bps": 3750, "limit_cents": 9000000,
                                                "attachment_cents": 100000, "stop_loss_cents": 25000000}
dup_rejected = False
try:
    book.freeze("T-0003", 1, seed["treaties"][5]["clause"])
except ReinError as exc:
    dup_rejected = exc.code == "TREATY_VERSION_EXISTS"
ok = versions == expected and first_ok and dup_rejected
save({"ok": ok, "versions": versions, "first_ok": first_ok, "dup_rejected": dup_rejected})
print("M03_OK treaties=%d versions=%d dup_rejected=%s" % (len(versions), sum(len(v) for v in versions.values()), dup_rejected))
raise SystemExit(0 if ok else 1)

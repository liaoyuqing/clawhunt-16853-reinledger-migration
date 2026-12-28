#!/usr/bin/env python3
"""Milestone check m08_dispute (deterministic; writes proof/A4/checks/m08_dispute.json)."""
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
    with open(os.path.join(EVID, "m08_dispute.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as handle:
        return json.load(handle)

from reinledger import ReinError
from reinledger.dispute import DisputeBook

seed = load(os.path.join("seed", "seed.json"))
datum = seed["dispute"]
book = DisputeBook()
book.open(datum["dispute_id"], datum["recovery_id"], datum["reason"], datum["original_amount_cents"])
frozen_code = None
try:
    book.attempt_settle(datum["recovery_id"], datum["original_amount_cents"])
except ReinError as exc:
    frozen_code = exc.code
book.award(datum["dispute_id"], datum["award_cents"], datum["evidence"])
settle_amended = book.attempt_settle(datum["recovery_id"], datum["award_cents"])
mismatch_code = None
try:
    book.attempt_settle(datum["recovery_id"], datum["original_amount_cents"])
except ReinError as exc:
    mismatch_code = exc.code
entries = book.entries()
verify = book.verify_chain(entries)
tampered = [dict(e) for e in entries]
tampered[0] = dict(tampered[0]); tampered[0]["data"] = dict(tampered[0]["data"]); tampered[0]["data"]["original_amount_cents"] += 1
verify_tampered = book.verify_chain(tampered)
ok = (frozen_code == "RECOVERY_FROZEN" and settle_amended and mismatch_code == "SETTLEMENT_MISMATCH"
      and len(entries) == 2 and verify and not verify_tampered)
save({"ok": ok, "frozen_code": frozen_code, "settle_amended": settle_amended, "mismatch_code": mismatch_code,
      "entries": len(entries), "verify": verify, "verify_tampered": verify_tampered,
      "award_cents": datum["award_cents"], "original_amount_cents": datum["original_amount_cents"]})
print("M08_OK frozen_blocked=%s awards=%d chain=%d verify=%s tamper_detected=%s" % (frozen_code is not None, 1, len(entries), verify, not verify_tampered))
raise SystemExit(0 if ok else 1)

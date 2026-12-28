#!/usr/bin/env python3
"""Milestone check m04_claims (deterministic; writes proof/A4/checks/m04_claims.json)."""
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
    with open(os.path.join(EVID, "m04_claims.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as handle:
        return json.load(handle)

from reinledger import ReinError
from reinledger.claims import ClaimBook

seed = load(os.path.join("seed", "seed.json"))
book = ClaimBook()
for claim in seed["claims"]:
    book.register({k: claim[k] for k in ("claim_id", "report_no", "treaty_id", "loss_cents", "age_days")})
dup_code = None
try:
    book.register({"claim_id": "CLM-DUP", "report_no": "RPT-2026-0001", "treaty_id": "T-0001", "loss_cents": 1})
except ReinError as exc:
    dup_code = exc.code
skip_code = None
try:
    book.transition("CLM-0001", "SETTLED")
except ReinError as exc:
    skip_code = exc.code
for state in ("ASSESSING", "APPROVED", "SETTLED"):
    book.transition("CLM-0001", state)
back_code = None
try:
    book.transition("CLM-0001", "APPROVED")
except ReinError as exc:
    back_code = exc.code
ok = (book.count() == 10 and dup_code == "CLAIM_DUPLICATE_REPORT_NO" and skip_code == "CLAIM_BAD_TRANSITION"
      and back_code == "CLAIM_BAD_TRANSITION" and book.get("CLM-0001")["state"] == "SETTLED")
save({"ok": ok, "claims": book.count(), "dup_code": dup_code, "skip_code": skip_code, "back_code": back_code})
print("M04_OK claims=%d dup_rejected=%s skip_rejected=%s back_rejected=%s" % (book.count(), dup_code is not None, skip_code is not None, back_code is not None))
raise SystemExit(0 if ok else 1)

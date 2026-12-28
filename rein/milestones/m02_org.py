#!/usr/bin/env python3
"""Milestone check m02_org (deterministic; writes proof/A4/checks/m02_org.json)."""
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
    with open(os.path.join(EVID, "m02_org.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as handle:
        return json.load(handle)

from reinledger import ReinError
from reinledger.orgs import admit

registry = load(os.path.join("seed", "seed.json"))["orgs"]
cases = [
    ("CED-01", "claim:register", "T-0001", 100, True, None),
    ("CED-02", "claim:register", "T-0003", 600, True, None),
    ("RE-01", "net:settle", "T-0004", 9999, True, None),
    ("BRK-01", "treaty:amend", "T-0002", 900, True, None),
    ("ARB-01", "dispute:award", "T-0003", 1, True, None),
    ("CED-01", "claim:register", "T-0003", 100, False, "ORG_TREATY_DENIED"),
    ("RE-02", "net:settle", "T-0004", 10, False, "ORG_INACTIVE"),
    ("CED-03", "claim:register", "T-0004", 10, False, "ORG_INACTIVE"),
    ("CED-02", "claim:register", "T-0003", 601, False, "ORG_CERT_EXPIRED"),
    ("BRK-01", "claim:register", "T-0001", 10, False, "ORG_ROLE_DENIED"),
]
allowed = denied = wrong = 0
details = []
for org_id, action, treaty, seq, expect_allow, expect_code in cases:
    try:
        admit(registry, org_id, action, treaty, seq)
        got_allow, got_code = True, None
    except ReinError as exc:
        got_allow, got_code = False, exc.code
    good = got_allow == expect_allow and got_code == expect_code
    if not good:
        wrong += 1
    if got_allow:
        allowed += 1
    else:
        denied += 1
    details.append({"org_id": org_id, "action": action, "allow": got_allow, "code": got_code, "good": good})
ok = wrong == 0 and allowed == 5 and denied == 5
save({"ok": ok, "allowed": allowed, "denied": denied, "wrong": wrong, "cases": details})
print("M02_OK allowed=%d denied=%d wrong=%d" % (allowed, denied, wrong))
raise SystemExit(0 if ok else 1)

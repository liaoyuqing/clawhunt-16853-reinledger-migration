#!/usr/bin/env python3
"""Milestone check m10_cutover (deterministic; writes proof/A4/checks/m10_cutover.json)."""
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
    with open(os.path.join(EVID, "m10_cutover.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as handle:
        return json.load(handle)

from reinledger import migration as mig

legacy = load(os.path.join("legacy", "chain_kv.json"))
snapshot = json.loads(json.dumps(legacy))
report = mig.migrate(legacy)
ok = (legacy == snapshot and report["legacy_readonly"] and report["balance"]["ok"] and report["dual_run"]["ok"]
      and report["dual_run"]["matched"] == 55 and report["vouchers"]["ok"] and report["vouchers"]["checked"] == 13
      and report["state_count"] == 55 and report["flow_count"] == 55 and len(report["state_classes"]) == 5
      and len(report["flows"]) == 8 and len(report["kotlin_artifacts"]) == 13)
save({"ok": ok, "state_count": report["state_count"], "flow_count": report["flow_count"],
      "state_classes": report["state_classes"], "flows": report["flows"],
      "balance_ok": report["balance"]["ok"], "balance_checked": report["balance"]["checked"],
      "dual_run_ok": report["dual_run"]["ok"], "dual_run_matched": report["dual_run"]["matched"],
      "vouchers_ok": report["vouchers"]["ok"], "vouchers_checked": report["vouchers"]["checked"],
      "legacy_readonly": report["legacy_readonly"], "legacy_sha256": report["legacy_sha256"],
      "corda_digest": report["corda_digest"], "kotlin_artifacts": report["kotlin_artifacts"]})
print("M10_OK states=%d flows=%d balance=ok dual_run=%d vouchers=ok legacy_readonly=%s corda_digest=%s" % (report["state_count"], report["flow_count"], report["dual_run"]["matched"], report["legacy_readonly"], report["corda_digest"][:16]))
raise SystemExit(0 if ok else 1)

#!/usr/bin/env python3
"""Milestone check m09_audit (deterministic; writes proof/A4/checks/m09_audit.json)."""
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
    with open(os.path.join(EVID, "m09_audit.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as handle:
        return json.load(handle)

import hashlib

proof = os.path.join(ROOT, "proof")
def read_json(rel):
    with open(os.path.join(proof, rel), encoding="utf-8") as handle:
        return json.load(handle)

def read_lines(rel):
    with open(os.path.join(proof, rel), encoding="utf-8") as handle:
        return [line for line in handle.read().splitlines() if line.strip()]

verdict = read_json(os.path.join("A2", "verdict.json"))
mut = read_json(os.path.join("A3", "summary.json"))
probe_lines = read_lines(os.path.join("A5", "probes.jsonl"))
trial_lines = read_lines(os.path.join("A5", "trial.jsonl"))
probes = [json.loads(line) for line in probe_lines]
blocked = sum(1 for p in probes if p.get("blocked") is True)
verdict_ok = verdict.get("ok") is True and verdict.get("gold", {}).get("passed") == 10 and verdict.get("empty", {}).get("passed") == 0
mut_ok = mut.get("valid") == 34 and mut.get("caught") == 34 and mut.get("escaped") == 0 and mut.get("hang") == 0
probe_ok = len(probes) == 10 and blocked == 10
trial_ok = len(trial_lines) >= 1 and any(json.loads(l).get("kind") == "blind_trial" for l in trial_lines)
ok = verdict_ok and mut_ok and probe_ok and trial_ok
digest = hashlib.sha256()
for rel in ("A2/verdict.json", "A3/summary.json", "A5/probes.jsonl", "A5/trial.jsonl"):
    with open(os.path.join(proof, rel), "rb") as handle:
        digest.update(handle.read())
save({"ok": ok, "verdict_ok": verdict_ok, "mutants_valid": mut.get("valid"), "mutants_caught": mut.get("caught"),
      "probes": len(probes), "probes_blocked": blocked, "trial_records": len(trial_lines),
      "audit_files_sha256": digest.hexdigest()})
print("M09_OK verdict=%s mutants=%s/%s probes=%d/%d trial=%s" % ("ok" if verdict_ok else "bad", mut.get("caught"), mut.get("valid"), blocked, len(probes), "ok" if trial_ok else "missing"))
raise SystemExit(0 if ok else 1)

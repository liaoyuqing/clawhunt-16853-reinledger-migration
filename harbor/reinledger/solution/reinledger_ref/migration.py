"""Sawtooth snapshot to Corda ledger mapping with balance check, dual-run reconciliation and cutover artifacts."""
import hashlib
import importlib.util
import json
import os
import sys

from . import ReinError
from .common import camel_case, canonical_hash

STATE_CLASS = {
    "treaty": "ReinTreatyState",
    "claim": "ReinClaimState",
    "recovery": "ReinRecoveryState",
    "voucher": "ReinVoucherState",
    "net": "ReinNetState",
}

FLOW_MAP = {
    ("treatyd", "create"): "TreatyCreateFlow",
    ("treatyd", "amend"): "TreatyAmendmentFlow",
    ("claimd", "register"): "ClaimRegistrationFlow",
    ("claimd", "assess"): "ClaimAssessmentFlow",
    ("netd", "book_recovery"): "RecoveryBookingFlow",
    ("netd", "issue_voucher"): "VoucherIssueFlow",
    ("netd", "upgrade_voucher"): "VoucherUpgradeFlow",
    ("netd", "settle_net"): "NetSettlementFlow",
}


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def map_state(entry):
    state_type = entry.get("state_type")
    state_class = STATE_CLASS.get(state_type)
    if state_class is None:
        raise ReinError("MIGRATION_UNKNOWN_STATE", str(state_type))
    payload = entry.get("payload") or {}
    fields = {}
    for key in sorted(payload):
        if key == "participants":
            continue
        fields[camel_case(key)] = payload[key]
    return {"state_class": state_class,
            "external_id": "%s#%d" % (entry["address"], entry["seq"]),
            "legacy_address": entry["address"], "legacy_seq": entry["seq"], "state_type": state_type,
            "treaty_id": payload.get("treaty_id", "GLOBAL"),
            "participants": sorted(payload.get("participants", [])), "fields": fields}


def map_tx(tx):
    key = (tx.get("family"), tx.get("action"))
    flow = FLOW_MAP.get(key)
    if flow is None:
        raise ReinError("MIGRATION_UNKNOWN_FLOW", "%s/%s" % key)
    state_class = STATE_CLASS.get(tx.get("state_type"))
    if state_class is None:
        raise ReinError("MIGRATION_UNKNOWN_STATE", str(tx.get("state_type")))
    amount = tx.get("amount_cents") or 0
    return {"flow": flow, "tx_id": tx["tx_id"], "seq": tx["seq"], "state_class": state_class,
            "external_id": "%s#%d" % (tx["address"], tx["seq"]),
            "debit_account": tx.get("debit_account") if amount else None,
            "credit_account": tx.get("credit_account") if amount else None,
            "amount_cents": amount}


def build_ledger(legacy):
    entries = sorted(legacy["entries"], key=lambda e: (e["seq"], e["address"]))
    txs = sorted(legacy["txs"], key=lambda t: t["seq"])
    return {"states": [map_state(e) for e in entries], "flows": [map_tx(t) for t in txs],
            "opening_balances": dict(legacy["meta"]["opening_balances"]),
            "height": legacy["meta"]["height"], "merkle_root": legacy["meta"]["merkle_root"]}


def balance_check(legacy):
    opening = dict(legacy["meta"]["opening_balances"])
    expected = legacy["meta"]["closing_balances"]
    balances = dict(opening)
    mismatches = []
    checked = 0
    for tx in sorted(legacy["txs"], key=lambda t: t["seq"]):
        amount = tx.get("amount_cents") or 0
        if amount <= 0:
            continue
        checked += 1
        debit = tx.get("debit_account")
        credit = tx.get("credit_account")
        if debit not in balances or credit not in balances:
            mismatches.append({"seq": tx["seq"], "kind": "UNKNOWN_ACCOUNT"})
            continue
        balances[debit] -= amount
        balances[credit] += amount
        if balances[debit] < 0:
            mismatches.append({"seq": tx["seq"], "account": debit, "kind": "NEGATIVE_BALANCE",
                               "balance": balances[debit]})
    closing = {key: balances.get(key) for key in sorted(balances)}
    for key in sorted(set(expected) | set(closing)):
        if expected.get(key) != closing.get(key):
            mismatches.append({"account": key, "kind": "CLOSING_MISMATCH",
                               "expected": expected.get(key), "actual": closing.get(key)})
    return {"checked": checked, "ok": not mismatches, "mismatches": mismatches, "closing": closing}


def _voucher_signature(voucher):
    text = "%s:%s:%d:%d:rein-v1" % (voucher["voucher_id"], voucher["claim_id"],
                                   voucher["amount_cents"], voucher["issued_seq"])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def verify_vouchers(legacy):
    checked = 0
    confirmed_total = 0
    mismatches = []
    for entry in sorted(legacy["entries"], key=lambda e: e["seq"]):
        if entry.get("state_type") != "voucher":
            continue
        checked += 1
        voucher = entry["payload"]
        if voucher.get("signature") != _voucher_signature(voucher):
            mismatches.append({"seq": entry["seq"], "voucher_id": voucher.get("voucher_id"),
                               "kind": "BAD_SIGNATURE"})
        if voucher.get("status") == "CONFIRMED":
            confirmed_total += voucher["amount_cents"]
    meta_total = legacy["meta"].get("voucher_confirmed_total_cents")
    if meta_total != confirmed_total:
        mismatches.append({"kind": "TOTAL_MISMATCH", "expected": meta_total, "actual": confirmed_total})
    return {"checked": checked, "confirmed_total_cents": confirmed_total,
            "ok": not mismatches, "mismatches": mismatches}


def _migrated_postings(ledger):
    balances = dict(ledger["opening_balances"])
    results = []
    for flow in sorted(ledger["flows"], key=lambda f: f["seq"]):
        amount = flow.get("amount_cents") or 0
        if amount:
            balances[flow["debit_account"]] -= amount
            balances[flow["credit_account"]] += amount
        results.append({"tx_id": flow["tx_id"], "seq": flow["seq"],
                        "debit_account": flow.get("debit_account") if amount else None,
                        "credit_account": flow.get("credit_account") if amount else None,
                        "amount_cents": amount, "balances": {k: balances[k] for k in sorted(balances)}})
    return results


def _load_legacy_processors(legacy_dir=None):
    if legacy_dir is None:
        legacy_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                  "legacy", "processors")
    if legacy_dir not in sys.path:
        sys.path.insert(0, legacy_dir)
    target = os.path.join(legacy_dir, "ledger_proc.py")
    spec = importlib.util.spec_from_file_location("rein_legacy_ledger_proc_16853", target)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def dual_run(legacy, ledger=None, legacy_dir=None):
    proc = _load_legacy_processors(legacy_dir)
    legacy_results = proc.run_legacy(legacy["txs"], legacy["meta"]["opening_balances"])
    migrated_results = _migrated_postings(ledger if ledger is not None else build_ledger(legacy))
    mismatches = []
    matched = 0
    if len(legacy_results) != len(migrated_results):
        mismatches.append({"kind": "COUNT_MISMATCH", "legacy": len(legacy_results),
                           "migrated": len(migrated_results)})
    for legacy_row, migrated_row in zip(legacy_results, migrated_results):
        if legacy_row == migrated_row:
            matched += 1
        else:
            diff_keys = [k for k in ("tx_id", "seq", "debit_account", "credit_account",
                                     "amount_cents", "balances") if legacy_row.get(k) != migrated_row.get(k)]
            mismatches.append({"seq": legacy_row.get("seq"), "kind": "RESULT_MISMATCH", "fields": diff_keys})
    return {"matched": matched, "mismatches": mismatches,
            "ok": not mismatches and len(legacy_results) == len(migrated_results)}


def render_kotlin(states, flows):
    artifacts = {}
    first_by_class = {}
    for state in sorted(states, key=lambda s: s["legacy_seq"]):
        first_by_class.setdefault(state["state_class"], state)
    for state_class in sorted(first_by_class):
        state = first_by_class[state_class]
        lines = ["// Generated by ReinLedger reference migration (Apache-2.0, synthetic fixture).",
                 "package net.reinledger.corda.generated", "",
                 "import net.corda.core.contracts.ContractState",
                 "import net.corda.core.identity.Party", "",
                 "data class %s(" % state_class,
                 "    val externalId: String,",
                 "    val participants: List<Party>,"]
        for name in sorted(state["fields"]):
            value = state["fields"][name]
            ktype = "Long" if _is_int(value) else "String"
            lines.append("    val %s: %s," % (name, ktype))
        lines += [") : ContractState", ""]
        artifacts["kotlin/states/%s.kt" % state_class] = "\n".join(lines)
    seen = set()
    for flow in sorted(flows, key=lambda f: f["seq"]):
        name = flow["flow"]
        if name in seen:
            continue
        seen.add(name)
        artifacts["kotlin/flows/%s.kt" % name] = "\n".join([
            "// Generated by ReinLedger reference migration (Apache-2.0, synthetic fixture).",
            "package net.reinledger.corda.generated", "",
            "import net.corda.core.flows.FlowLogic", "",
            "class %s(private val externalId: String) : FlowLogic<Unit>() {" % name,
            "    override fun call() {",
            "        require(externalId.isNotEmpty()) { \"externalId required\" }",
            "    }",
            "}", ""])
    return artifacts


def migrate(legacy, out_dir=None, legacy_dir=None):
    before = canonical_hash(legacy)
    ledger = build_ledger(legacy)
    balance = balance_check(legacy)
    dual = dual_run(legacy, ledger=ledger, legacy_dir=legacy_dir)
    vouchers = verify_vouchers(legacy)
    after = canonical_hash(legacy)
    kotlin = render_kotlin(ledger["states"], ledger["flows"])
    report = {"state_count": len(ledger["states"]), "flow_count": len(ledger["flows"]),
              "state_classes": sorted(set(s["state_class"] for s in ledger["states"])),
              "flows": sorted(set(f["flow"] for f in ledger["flows"])),
              "balance": balance, "dual_run": dual, "vouchers": vouchers,
              "legacy_readonly": before == after, "legacy_sha256": before,
              "kotlin_artifacts": sorted(kotlin),
              "corda_digest": canonical_hash({"states": ledger["states"], "flows": ledger["flows"]})}
    if out_dir is not None:
        for rel_path, text in kotlin.items():
            target = os.path.join(out_dir, *rel_path.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
        with open(os.path.join(out_dir, "corda_ledger.json"), "w", encoding="utf-8", newline="\n") as handle:
            json.dump(ledger, handle, indent=1, sort_keys=True)
            handle.write("\n")
        with open(os.path.join(out_dir, "migration_report.json"), "w", encoding="utf-8", newline="\n") as handle:
            json.dump(report, handle, indent=1, sort_keys=True)
            handle.write("\n")
    return report


def migrate_from_disk(legacy_path, out_dir, legacy_dir=None):
    with open(legacy_path, "rb") as handle:
        raw = handle.read()
    file_hash_before = hashlib.sha256(raw).hexdigest()
    legacy = json.loads(raw.decode("utf-8"))
    report = migrate(legacy, out_dir=out_dir, legacy_dir=legacy_dir)
    with open(legacy_path, "rb") as handle:
        file_hash_after = hashlib.sha256(handle.read()).hexdigest()
    report["legacy_file_sha256"] = file_hash_before
    report["legacy_file_unchanged"] = file_hash_before == file_hash_after
    return report

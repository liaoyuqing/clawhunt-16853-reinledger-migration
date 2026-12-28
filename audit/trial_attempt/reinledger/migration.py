"""Sawtooth to Corda migration: mapping, reconciliation and artifacts."""
import copy
import hashlib
import importlib.util
import json
import os
import sys

from . import ReinError
from .common import canonical_hash, canonical_json, is_int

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

_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_LEGACY_DIR = os.path.join(os.path.dirname(_PKG_DIR), "legacy", "processors")
_ROW_FIELDS = ("tx_id", "seq", "debit_account", "credit_account", "amount_cents", "balances")


def camel_case(key):
    parts = str(key).split("_")
    first = parts[0]
    rest = [part[:1].upper() + part[1:] for part in parts[1:]]
    return first + "".join(rest)


def map_state(entry):
    state_type = entry.get("state_type")
    if state_type not in STATE_CLASS:
        raise ReinError("MIGRATION_UNKNOWN_STATE", state_type)
    payload = entry.get("payload") or {}
    address = entry.get("address")
    seq = entry.get("seq")
    treaty_id = payload.get("treaty_id", "GLOBAL")
    participants = sorted(payload.get("participants") or [])
    fields = {}
    for key in sorted(payload):
        if key == "participants":
            continue
        fields[camel_case(key)] = copy.deepcopy(payload[key])
    return {
        "state_class": STATE_CLASS[state_type],
        "external_id": "%s#%s" % (address, seq),
        "legacy_address": address,
        "legacy_seq": seq,
        "state_type": state_type,
        "treaty_id": treaty_id,
        "participants": participants,
        "fields": fields,
    }


def map_tx(tx):
    flow = FLOW_MAP.get((tx.get("family"), tx.get("action")))
    if flow is None:
        raise ReinError("MIGRATION_UNKNOWN_FLOW", "%s:%s" % (tx.get("family"), tx.get("action")))
    state_type = tx.get("state_type")
    if state_type not in STATE_CLASS:
        raise ReinError("MIGRATION_UNKNOWN_STATE", state_type)
    amount = tx.get("amount_cents") or 0
    debit = tx.get("debit_account") if amount else None
    credit = tx.get("credit_account") if amount else None
    return {
        "flow": flow,
        "tx_id": tx.get("tx_id"),
        "seq": tx.get("seq"),
        "state_class": STATE_CLASS[state_type],
        "external_id": "%s#%s" % (tx.get("address"), tx.get("seq")),
        "debit_account": debit,
        "credit_account": credit,
        "amount_cents": amount,
    }


def build_ledger(legacy):
    states = [map_state(entry) for entry in legacy.get("entries", [])]
    states.sort(key=lambda s: (s["legacy_seq"], s["legacy_address"]))
    flows = [map_tx(tx) for tx in legacy.get("txs", [])]
    flows.sort(key=lambda f: f["seq"])
    meta = legacy.get("meta", {})
    return {
        "states": states,
        "flows": flows,
        "opening_balances": copy.deepcopy(meta.get("opening_balances", {})),
        "height": meta.get("height"),
        "merkle_root": meta.get("merkle_root"),
    }


def balance_check(legacy):
    meta = legacy.get("meta", {})
    balances = copy.deepcopy(meta.get("opening_balances", {}))
    mismatches = []
    checked = 0
    for tx in sorted(legacy.get("txs", []), key=lambda t: t.get("seq", 0)):
        amount = tx.get("amount_cents") or 0
        if not is_int(amount):
            raise ReinError("AMOUNT_INVALID", tx.get("tx_id"))
        if amount <= 0:
            continue
        checked += 1
        debit = tx.get("debit_account")
        credit = tx.get("credit_account")
        for account in (debit, credit):
            if account not in balances:
                mismatches.append({
                    "kind": "UNKNOWN_ACCOUNT",
                    "tx_id": tx.get("tx_id"),
                    "seq": tx.get("seq"),
                    "account": account,
                })
                balances[account] = 0
        balances[debit] = balances[debit] - amount
        balances[credit] = balances[credit] + amount
        if balances[debit] < 0:
            mismatches.append({
                "kind": "NEGATIVE_BALANCE",
                "tx_id": tx.get("tx_id"),
                "seq": tx.get("seq"),
                "account": debit,
                "balance": balances[debit],
            })
    closing = dict(sorted(balances.items()))
    expected = meta.get("closing_balances", {})
    for account in sorted(set(closing) | set(expected)):
        if closing.get(account) != expected.get(account):
            mismatches.append({
                "kind": "CLOSING_MISMATCH",
                "account": account,
                "expected_cents": expected.get(account),
                "actual_cents": closing.get(account),
            })
    return {"checked": checked, "ok": not mismatches, "mismatches": mismatches, "closing": closing}


def _voucher_signature(voucher_id, claim_id, amount_cents, issued_seq):
    text = "%s:%s:%s:%s:rein-v1" % (voucher_id, claim_id, amount_cents, issued_seq)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def verify_vouchers(legacy):
    mismatches = []
    checked = 0
    confirmed_total = 0
    voucher_entries = [e for e in legacy.get("entries", []) if e.get("state_type") == "voucher"]
    voucher_entries.sort(key=lambda e: e.get("seq", 0))
    for entry in voucher_entries:
        checked += 1
        payload = entry.get("payload") or {}
        voucher_id = payload.get("voucher_id")
        claim_id = payload.get("claim_id")
        amount_cents = payload.get("amount_cents")
        issued_seq = payload.get("issued_seq")
        expected_signature = _voucher_signature(voucher_id, claim_id, amount_cents, issued_seq)
        if payload.get("signature") != expected_signature:
            mismatches.append({
                "kind": "BAD_SIGNATURE",
                "voucher_id": voucher_id,
                "address": entry.get("address"),
                "seq": entry.get("seq"),
            })
        if payload.get("status") == "CONFIRMED":
            if not is_int(amount_cents):
                raise ReinError("AMOUNT_INVALID", voucher_id)
            confirmed_total += amount_cents
    expected_total = legacy.get("meta", {}).get("voucher_confirmed_total_cents")
    if confirmed_total != expected_total:
        mismatches.append({
            "kind": "TOTAL_MISMATCH",
            "expected_cents": expected_total,
            "confirmed_total_cents": confirmed_total,
        })
    return {
        "checked": checked,
        "confirmed_total_cents": confirmed_total,
        "ok": not mismatches,
        "mismatches": mismatches,
    }


def _run_legacy_side(legacy, legacy_dir):
    legacy_dir = os.path.abspath(os.fspath(legacy_dir))
    proc_path = os.path.join(legacy_dir, "ledger_proc.py")
    txs = legacy.get("txs", [])
    opening = legacy.get("meta", {}).get("opening_balances", {})
    families = sorted({tx.get("family") for tx in txs if tx.get("family")})
    saved_modules = {}
    for name in families:
        if name in sys.modules:
            saved_modules[name] = sys.modules.pop(name)
    inserted = False
    previous_dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        sys.path.insert(0, legacy_dir)
        inserted = True
        spec = importlib.util.spec_from_file_location("_reinledger_legacy_ledger_proc", proc_path)
        if spec is None or spec.loader is None:
            raise ImportError("cannot load %s" % (proc_path,))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.run_legacy(copy.deepcopy(txs), dict(opening))
    finally:
        if inserted:
            try:
                sys.path.remove(legacy_dir)
            except ValueError:
                pass
        for name in families:
            sys.modules.pop(name, None)
        sys.modules.update(saved_modules)
        sys.dont_write_bytecode = previous_dont_write


def _migrated_rows(ledger, fallback_opening=None):
    if "opening_balances" in ledger and ledger["opening_balances"] is not None:
        balances = copy.deepcopy(ledger["opening_balances"])
    else:
        balances = copy.deepcopy(fallback_opening or {})
    rows = []
    for flow in sorted(ledger.get("flows", []), key=lambda f: f.get("seq", 0)):
        amount = flow.get("amount_cents") or 0
        if amount:
            debit = flow.get("debit_account")
            credit = flow.get("credit_account")
            balances[debit] = balances.get(debit, 0) - amount
            balances[credit] = balances.get(credit, 0) + amount
        rows.append({
            "tx_id": flow.get("tx_id"),
            "seq": flow.get("seq"),
            "debit_account": flow.get("debit_account") if amount else None,
            "credit_account": flow.get("credit_account") if amount else None,
            "amount_cents": amount,
            "balances": dict(sorted(balances.items())),
        })
    return rows


def dual_run(legacy, ledger=None, legacy_dir=None):
    if ledger is None:
        ledger = build_ledger(legacy)
    directory = _DEFAULT_LEGACY_DIR if legacy_dir is None else legacy_dir
    legacy_rows = _run_legacy_side(legacy, directory)
    migrated_rows = _migrated_rows(ledger, fallback_opening=legacy.get("meta", {}).get("opening_balances", {}))
    mismatches = []
    matched = 0
    common_len = min(len(legacy_rows), len(migrated_rows))
    for index in range(common_len):
        legacy_row = legacy_rows[index]
        migrated_row = migrated_rows[index]
        differing = [f for f in _ROW_FIELDS if legacy_row.get(f) != migrated_row.get(f)]
        if not differing:
            matched += 1
            continue
        seq = legacy_row.get("seq", migrated_row.get("seq"))
        mismatches.append({"seq": seq, "kind": "RESULT_MISMATCH", "fields": differing})
    if len(legacy_rows) != len(migrated_rows):
        mismatches.append({
            "kind": "COUNT_MISMATCH",
            "legacy_count": len(legacy_rows),
            "migrated_count": len(migrated_rows),
        })
    return {"matched": matched, "mismatches": mismatches, "ok": not mismatches and len(legacy_rows) == len(migrated_rows)}


def render_kotlin(states, flows):
    artifacts = {}
    by_class = {}
    for state in states:
        cls = state.get("state_class")
        if cls is None:
            continue
        current = by_class.get(cls)
        if current is None or state.get("legacy_seq", 0) < current.get("legacy_seq", 0):
            by_class[cls] = state
    for cls in sorted(by_class):
        state = by_class[cls]
        fields = state.get("fields") or {}
        lines = [
            "package net.reinledger.corda.generated",
            "",
            "import net.corda.core.contracts.ContractState",
            "import net.corda.core.identity.Party",
            "",
            "data class %s(" % (cls,),
            "    val externalId: String,",
            "    val participants: List<Party>,",
        ]
        for name in sorted(fields):
            value = fields[name]
            kind = "Long" if is_int(value) else "String"
            lines.append("    val %s: %s," % (name, kind))
        lines.append(") : ContractState")
        artifacts["kotlin/states/%s.kt" % (cls,)] = "\n".join(lines) + "\n"
    flow_names = sorted({flow.get("flow") for flow in flows if flow.get("flow")})
    for name in flow_names:
        lines = [
            "package net.reinledger.corda.generated",
            "",
            "import net.corda.core.flows.FlowLogic",
            "",
            "class %s(private val externalId: String) : FlowLogic<Unit>() {" % (name,),
            "    override fun call() {",
            "        require(externalId.isNotEmpty()) { \"externalId required\" }",
            "    }",
            "}",
        ]
        artifacts["kotlin/flows/%s.kt" % (name,)] = "\n".join(lines) + "\n"
    return dict(sorted(artifacts.items()))


def migrate(legacy, out_dir=None, legacy_dir=None):
    legacy_hash_before = canonical_hash(legacy)
    ledger = build_ledger(legacy)
    balance = balance_check(legacy)
    dual = dual_run(legacy, ledger=ledger, legacy_dir=legacy_dir)
    vouchers = verify_vouchers(legacy)
    kotlin = render_kotlin(ledger["states"], ledger["flows"])
    states = ledger["states"]
    flows = ledger["flows"]
    legacy_hash_after = canonical_hash(legacy)
    report = {
        "state_count": len(states),
        "flow_count": len(flows),
        "state_classes": sorted({state["state_class"] for state in states}),
        "flows": sorted({flow["flow"] for flow in flows}),
        "balance": balance,
        "dual_run": dual,
        "vouchers": vouchers,
        "legacy_readonly": legacy_hash_after == legacy_hash_before,
        "legacy_sha256": legacy_hash_before,
        "kotlin_artifacts": sorted(kotlin),
        "corda_digest": canonical_hash({"states": states, "flows": flows}),
    }
    if out_dir is not None:
        out_path = os.fspath(out_dir)
        os.makedirs(out_path, exist_ok=True)
        for rel in sorted(kotlin):
            path = os.path.join(out_path, *rel.split("/"))
            parent = os.path.dirname(path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(kotlin[rel])
        with open(os.path.join(out_path, "corda_ledger.json"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(canonical_json(ledger))
        with open(os.path.join(out_path, "migration_report.json"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(canonical_json(report))
    return report


def migrate_from_disk(legacy_path, out_dir, legacy_dir=None):
    path = os.fspath(legacy_path)
    with open(path, "rb") as handle:
        raw = handle.read()
    file_hash_before = hashlib.sha256(raw).hexdigest()
    legacy = json.loads(raw.decode("utf-8"))
    report = migrate(legacy, out_dir=out_dir, legacy_dir=legacy_dir)
    with open(path, "rb") as handle:
        file_hash_after = hashlib.sha256(handle.read()).hexdigest()
    report = dict(report)
    report["legacy_file_sha256"] = file_hash_before
    report["legacy_file_unchanged"] = file_hash_after == file_hash_before
    return report

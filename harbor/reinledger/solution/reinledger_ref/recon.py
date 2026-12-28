"""Three-way reconciliation of policy detail, ledger and bank statement lines."""
from . import ReinError


def _index(lines, source):
    out = {}
    for line in lines:
        key = line.get("key")
        amount = line.get("amount_cents")
        if not isinstance(amount, int) or isinstance(amount, bool):
            raise ReinError("AMOUNT_INVALID", "%s:%s" % (source, key))
        if key in out:
            raise ReinError("RECON_DUPLICATE_KEY", "%s:%s" % (source, key))
        out[key] = amount
    return out


def reconcile(policy_lines, ledger_lines, bank_lines):
    policy = _index(policy_lines, "policy")
    ledger = _index(ledger_lines, "ledger")
    bank = _index(bank_lines, "bank")
    keys = sorted(set(policy) | set(ledger) | set(bank))
    matched = 0
    differences = []
    for key in keys:
        pv = policy.get(key)
        lv = ledger.get(key)
        bv = bank.get(key)
        if pv is not None and lv is not None and bv is not None and pv == lv == bv:
            matched += 1
            continue
        if pv is not None and lv is not None and bv is None:
            kind = "MISSING_BANK"
        elif pv is not None and bv is not None and lv is None:
            kind = "MISSING_LEDGER"
        elif lv is not None and bv is not None and pv is None:
            kind = "MISSING_POLICY"
        elif pv is None or lv is None or bv is None:
            kind = "INCOMPLETE"
        elif pv == lv:
            kind = "BANK_DIFF"
        elif pv == bv:
            kind = "LEDGER_DIFF"
        elif lv == bv:
            kind = "POLICY_DIFF"
        else:
            kind = "TRIPLE_DIFF"
        parked = (pv if pv is not None else 0) - (bv if bv is not None else 0)
        differences.append({"key": key, "policy_cents": pv, "ledger_cents": lv, "bank_cents": bv,
                            "kind": kind, "parked_cents": parked})
    return {"matched": matched, "differences": differences,
            "parked_cents": sum(abs(d["parked_cents"]) for d in differences)}

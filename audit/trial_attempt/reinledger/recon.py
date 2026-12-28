"""Three-way reconciliation of policy, ledger and bank lines."""
from . import ReinError
from .common import is_int


def _index(lines):
    out = {}
    for line in lines:
        if not isinstance(line, dict) or "key" not in line:
            raise ReinError("AMOUNT_INVALID", "line requires key")
        amount = line.get("amount_cents")
        if not is_int(amount):
            raise ReinError("AMOUNT_INVALID", "%r" % (amount,))
        key = line["key"]
        if key in out:
            raise ReinError("RECON_DUPLICATE_KEY", str(key))
        out[key] = amount
    return out


def reconcile(policy_lines, ledger_lines, bank_lines):
    policy = _index(policy_lines)
    ledger = _index(ledger_lines)
    bank = _index(bank_lines)
    matched = 0
    differences = []
    parked_total = 0
    keys = sorted(set(policy) | set(ledger) | set(bank))
    for key in keys:
        in_p = key in policy
        in_l = key in ledger
        in_b = key in bank
        p = policy.get(key)
        l = ledger.get(key)
        b = bank.get(key)
        if in_p and in_l and in_b:
            if p == l == b:
                matched += 1
                continue
            if p == l:
                kind = "BANK_DIFF"
            elif p == b:
                kind = "LEDGER_DIFF"
            elif l == b:
                kind = "POLICY_DIFF"
            else:
                kind = "TRIPLE_DIFF"
        elif in_p and in_l:
            kind = "MISSING_BANK"
        elif in_p and in_b:
            kind = "MISSING_LEDGER"
        elif in_l and in_b:
            kind = "MISSING_POLICY"
        else:
            kind = "INCOMPLETE"
        parked = (p or 0) - (b or 0)
        parked_total += abs(parked)
        differences.append({
            "key": key,
            "policy_cents": p,
            "ledger_cents": l,
            "bank_cents": b,
            "kind": kind,
            "parked_cents": parked,
        })
    return {"matched": matched, "differences": differences, "parked_cents": parked_total}

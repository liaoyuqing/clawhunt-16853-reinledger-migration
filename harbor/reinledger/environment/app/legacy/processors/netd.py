"""netd: legacy recovery/voucher/net-settlement processor with synthetic voucher signatures."""
import hashlib

FAMILY = "netd"
ACTIONS = {"book_recovery", "issue_voucher", "upgrade_voucher", "settle_net"}


def voucher_signature(voucher_id, claim_id, amount_cents, issued_seq):
    text = "%s:%s:%d:%d:rein-v1" % (voucher_id, claim_id, amount_cents, issued_seq)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def verify_voucher(voucher):
    expected = voucher_signature(voucher["voucher_id"], voucher["claim_id"],
                                voucher["amount_cents"], voucher["issued_seq"])
    return voucher.get("signature") == expected


def validate(tx):
    if tx.get("family") != FAMILY or tx.get("action") not in ACTIONS:
        raise ValueError("netd rejected transaction")


def process(tx, balances):
    validate(tx)
    amount = tx.get("amount_cents") or 0
    debit = tx.get("debit_account") if amount else None
    credit = tx.get("credit_account") if amount else None
    if amount:
        if amount < 0:
            raise ValueError("netd requires non-negative posting amounts")
        balances[debit] = balances.get(debit, 0) - amount
        balances[credit] = balances.get(credit, 0) + amount
    return {"tx_id": tx["tx_id"], "seq": tx["seq"], "debit_account": debit, "credit_account": credit,
            "amount_cents": amount, "balances": dict(sorted(balances.items()))}

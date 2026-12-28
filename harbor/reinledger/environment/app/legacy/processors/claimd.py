"""claimd: legacy claim registration/assessment processor (posting-free)."""
FAMILY = "claimd"
ACTIONS = {"register", "assess"}


def validate(tx):
    if tx.get("family") != FAMILY or tx.get("action") not in ACTIONS:
        raise ValueError("claimd rejected transaction")
    if tx.get("amount_cents"):
        raise ValueError("claimd transactions carry no value")


def process(tx, balances):
    validate(tx)
    return {"tx_id": tx["tx_id"], "seq": tx["seq"], "debit_account": None, "credit_account": None,
            "amount_cents": 0, "balances": dict(sorted(balances.items()))}

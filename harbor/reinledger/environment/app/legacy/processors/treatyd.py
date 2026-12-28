"""treatyd: legacy treaty clause processor. Posting-free; validates family/action."""
FAMILY = "treatyd"
ACTIONS = {"create", "amend"}


def validate(tx):
    if tx.get("family") != FAMILY or tx.get("action") not in ACTIONS:
        raise ValueError("treatyd rejected transaction")
    if tx.get("amount_cents"):
        raise ValueError("treatyd transactions carry no value")


def process(tx, balances):
    validate(tx)
    return {"tx_id": tx["tx_id"], "seq": tx["seq"], "debit_account": None, "credit_account": None,
            "amount_cents": 0, "balances": dict(sorted(balances.items()))}

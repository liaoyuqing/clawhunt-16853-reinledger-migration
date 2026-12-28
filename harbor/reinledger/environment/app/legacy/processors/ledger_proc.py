"""Legacy Sawtooth-style transaction processors (synthetic Python model)."""
import importlib
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    return importlib.import_module(name)


def run_legacy(txs, opening_balances):
    """Apply legacy transactions sequentially using per-family processors.
    Returns one result per transaction including a snapshot of all balances."""
    balances = dict(opening_balances)
    results = []
    for tx in sorted(txs, key=lambda t: t["seq"]):
        proc = _load(tx["family"])
        result = proc.process(tx, balances)
        results.append(result)
    return results

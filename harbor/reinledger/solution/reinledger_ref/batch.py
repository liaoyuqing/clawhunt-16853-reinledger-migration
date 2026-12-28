"""Batch settlement: idempotent batches, monotonic sequence and confirmation-depth reorg rollback."""
from . import ReinError
from .common import canonical_hash


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_entries(entries):
    if not isinstance(entries, list):
        raise ReinError("BATCH_BAD_ENTRY", "entries must be a list")
    normalized = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ReinError("BATCH_BAD_ENTRY", "entry must be a dict")
        account = entry.get("account")
        amount = entry.get("amount_cents")
        if not isinstance(account, str) or not account:
            raise ReinError("BATCH_BAD_ENTRY", "account required")
        if not _is_int(amount):
            raise ReinError("BATCH_BAD_ENTRY", "amount_cents must be int")
        normalized.append({"account": account, "amount_cents": amount})
    return normalized


class SettlementEngine:
    def __init__(self, confirmation_depth=6):
        if not _is_int(confirmation_depth) or confirmation_depth < 1:
            raise ReinError("BATCH_BAD_DEPTH", str(confirmation_depth))
        self.confirmation_depth = confirmation_depth
        self._blocks = []
        self._applied = {}
        self._balances = {}
        self._next_seq = 1

    def _recompute(self):
        balances = {}
        for block in self._blocks:
            for entry in block["entries"]:
                account = entry["account"]
                balances[account] = balances.get(account, 0) + entry["amount_cents"]
        self._balances = balances

    def balances(self):
        return dict(sorted(self._balances.items()))

    def block_hashes(self):
        return [block["hash"] for block in self._blocks]

    def confirmations(self, height):
        tip = len(self._blocks)
        if height < 1 or height > tip:
            return 0
        return tip - height + 1

    def settle(self, batch_id, seq, entries):
        if not isinstance(batch_id, str) or not batch_id:
            raise ReinError("BATCH_BAD_ID", "batch_id required")
        if not _is_int(seq):
            raise ReinError("SEQ_INVALID", str(seq))
        normalized = _validate_entries(entries)
        if batch_id in self._applied:
            record = self._applied[batch_id]
            if record["seq"] == seq and record["entries"] == normalized:
                return {"batch_id": batch_id, "seq": seq, "height": record["height"],
                        "replayed": True, "balances": self.balances()}
            raise ReinError("BATCH_CONFLICT", batch_id)
        if seq < self._next_seq:
            raise ReinError("SEQ_STALE", str(seq))
        if seq > self._next_seq:
            raise ReinError("SEQ_GAP", str(seq))
        height = len(self._blocks) + 1
        prev_hash = self._blocks[-1]["hash"] if self._blocks else "GENESIS"
        block = {"height": height, "seq": seq, "batch_id": batch_id,
                 "entries": [dict(e) for e in normalized], "prev_hash": prev_hash}
        block["hash"] = canonical_hash(block)
        self._blocks.append(block)
        self._applied[batch_id] = {"seq": seq, "entries": [dict(e) for e in normalized], "height": height}
        self._recompute()
        self._next_seq = seq + 1
        return {"batch_id": batch_id, "seq": seq, "height": height, "replayed": False,
                "balances": self.balances()}

    def rollback_to(self, height):
        if not _is_int(height) or height < 1 or height >= len(self._blocks):
            raise ReinError("ROLLBACK_BAD_HEIGHT", str(height))
        tip = len(self._blocks)
        if tip - height > self.confirmation_depth:
            raise ReinError("ROLLBACK_TOO_DEEP", "height=%d tip=%d" % (height, tip))
        removed = self._blocks[height:]
        self._blocks = self._blocks[:height]
        for block in removed:
            self._applied.pop(block["batch_id"], None)
        self._recompute()
        self._next_seq = self._blocks[-1]["seq"] + 1
        return {"rolled_back": [block["batch_id"] for block in removed],
                "tip_height": len(self._blocks), "balances": self.balances()}

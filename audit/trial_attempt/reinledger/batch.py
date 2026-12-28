"""Settlement batches, sequencing and reorg rollback."""
import copy

from . import ReinError
from .common import canonical_hash, is_int


class SettlementEngine:
    def __init__(self, confirmation_depth=6):
        if not is_int(confirmation_depth) or confirmation_depth < 1:
            raise ReinError("BATCH_BAD_DEPTH", confirmation_depth)
        self.confirmation_depth = confirmation_depth
        self._blocks = []
        self._by_batch = {}

    def _compute_balances(self, blocks=None):
        balances = {}
        for block in (self._blocks if blocks is None else blocks):
            for entry in block["entries"]:
                account = entry["account"]
                balances[account] = balances.get(account, 0) + entry["amount_cents"]
        return dict(sorted(balances.items()))

    def settle(self, batch_id, seq, entries):
        if not isinstance(batch_id, str) or batch_id == "":
            raise ReinError("BATCH_BAD_ID", batch_id)
        if not is_int(seq):
            raise ReinError("SEQ_INVALID", seq)
        if not isinstance(entries, list):
            raise ReinError("BATCH_BAD_ENTRY", "entries must be a list")
        for entry in entries:
            if not isinstance(entry, dict):
                raise ReinError("BATCH_BAD_ENTRY", entry)
            account = entry.get("account")
            amount = entry.get("amount_cents")
            if not isinstance(account, str) or account == "" or not is_int(amount):
                raise ReinError("BATCH_BAD_ENTRY", entry)
        stored = copy.deepcopy(entries)
        existing = self._by_batch.get(batch_id)
        if existing is not None:
            if existing["seq"] == seq and existing["entries"] == stored:
                return {
                    "batch_id": batch_id,
                    "seq": seq,
                    "height": existing["height"],
                    "replayed": True,
                    "balances": self.balances(),
                }
            raise ReinError("BATCH_CONFLICT", batch_id)
        last_seq = self._blocks[-1]["seq"] if self._blocks else 0
        if seq < last_seq + 1:
            raise ReinError("SEQ_STALE", seq)
        if seq > last_seq + 1:
            raise ReinError("SEQ_GAP", seq)
        height = len(self._blocks) + 1
        prev_hash = self._blocks[-1]["hash"] if self._blocks else "GENESIS"
        block = {
            "height": height,
            "seq": seq,
            "batch_id": batch_id,
            "entries": stored,
            "prev_hash": prev_hash,
        }
        block["hash"] = canonical_hash(block)
        self._blocks.append(block)
        self._by_batch[batch_id] = {"seq": seq, "entries": copy.deepcopy(stored), "height": height}
        return {
            "batch_id": batch_id,
            "seq": seq,
            "height": height,
            "replayed": False,
            "balances": self.balances(),
        }

    def balances(self):
        return self._compute_balances()

    def block_hashes(self):
        return [block["hash"] for block in self._blocks]

    def confirmations(self, height):
        tip = len(self._blocks)
        if not is_int(height) or height < 1 or height > tip:
            return 0
        return tip - height + 1

    def rollback_to(self, height):
        tip = len(self._blocks)
        if not is_int(height) or height < 1 or height >= tip:
            raise ReinError("ROLLBACK_BAD_HEIGHT", height)
        if tip - height > self.confirmation_depth:
            raise ReinError("ROLLBACK_TOO_DEEP", height)
        removed = self._blocks[height:]
        self._blocks = self._blocks[:height]
        for block in removed:
            self._by_batch.pop(block["batch_id"], None)
        return {
            "rolled_back": [block["batch_id"] for block in removed],
            "tip_height": len(self._blocks),
            "balances": self.balances(),
        }

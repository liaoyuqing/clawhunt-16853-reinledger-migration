"""Dispute book: freeze a recovery, allow an arbitrated amendment, keep a hash-linked evidence chain."""
from . import ReinError
from .common import canonical_hash


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class DisputeBook:
    def __init__(self):
        self._disputes = {}
        self._frozen = {}
        self._awards = {}
        self._ledger = []
        self._head = "GENESIS"

    def _append(self, kind, data):
        entry = {"seq": len(self._ledger) + 1, "kind": kind, "data": dict(data), "prev_hash": self._head}
        entry["entry_hash"] = canonical_hash(entry)
        self._head = entry["entry_hash"]
        self._ledger.append(entry)
        return self.entries()[-1]

    def entries(self):
        return [{"seq": e["seq"], "kind": e["kind"], "data": dict(e["data"]),
                 "prev_hash": e["prev_hash"], "entry_hash": e["entry_hash"]} for e in self._ledger]

    def open(self, dispute_id, recovery_id, reason, original_amount_cents):
        if dispute_id in self._disputes:
            raise ReinError("DISPUTE_EXISTS", dispute_id)
        if not isinstance(reason, str) or not reason.strip():
            raise ReinError("DISPUTE_BAD_REASON", "reason required")
        if not _is_int(original_amount_cents) or original_amount_cents < 0:
            raise ReinError("AMOUNT_INVALID", "original_amount_cents")
        if recovery_id in self._frozen:
            raise ReinError("RECOVERY_ALREADY_FROZEN", recovery_id)
        self._disputes[dispute_id] = {"recovery_id": recovery_id, "reason": reason,
                                      "original_amount_cents": original_amount_cents,
                                      "status": "OPEN", "awarded_cents": None}
        self._frozen[recovery_id] = dispute_id
        return self._append("OPEN", {"dispute_id": dispute_id, "recovery_id": recovery_id,
                                     "reason": reason, "original_amount_cents": original_amount_cents})

    def is_frozen(self, recovery_id):
        return recovery_id in self._frozen

    def attempt_settle(self, recovery_id, amount_cents):
        if recovery_id in self._frozen:
            raise ReinError("RECOVERY_FROZEN", recovery_id)
        if not _is_int(amount_cents) or amount_cents < 0:
            raise ReinError("AMOUNT_INVALID", "amount_cents")
        award = self._awards.get(recovery_id)
        if award is not None and amount_cents != award:
            raise ReinError("SETTLEMENT_MISMATCH", recovery_id)
        return True

    def award(self, dispute_id, new_amount_cents, evidence):
        dispute = self._disputes.get(dispute_id)
        if dispute is None:
            raise ReinError("DISPUTE_UNKNOWN", dispute_id)
        if dispute["status"] != "OPEN":
            raise ReinError("DISPUTE_CLOSED", dispute_id)
        if not _is_int(new_amount_cents) or new_amount_cents < 0:
            raise ReinError("AMOUNT_INVALID", "new_amount_cents")
        if not isinstance(evidence, dict) or not evidence:
            raise ReinError("DISPUTE_BAD_EVIDENCE", "evidence required")
        recovery_id = dispute["recovery_id"]
        dispute["status"] = "AWARDED"
        dispute["awarded_cents"] = new_amount_cents
        self._frozen.pop(recovery_id, None)
        self._awards[recovery_id] = new_amount_cents
        return self._append("AWARD", {"dispute_id": dispute_id, "recovery_id": recovery_id,
                                      "from_cents": dispute["original_amount_cents"],
                                      "to_cents": new_amount_cents, "evidence": dict(evidence)})

    def status(self, dispute_id):
        dispute = self._disputes.get(dispute_id)
        if dispute is None:
            raise ReinError("DISPUTE_UNKNOWN", dispute_id)
        return dict(dispute)

    def verify_chain(self, entries=None):
        chain = self._ledger if entries is None else entries
        head = "GENESIS"
        for index, entry in enumerate(chain, start=1):
            if entry.get("seq") != index or entry.get("prev_hash") != head:
                return False
            body = {"seq": entry.get("seq"), "kind": entry.get("kind"),
                    "data": entry.get("data"), "prev_hash": entry.get("prev_hash")}
            if entry.get("entry_hash") != canonical_hash(body):
                return False
            head = entry["entry_hash"]
        if entries is None:
            return head == self._head
        return True

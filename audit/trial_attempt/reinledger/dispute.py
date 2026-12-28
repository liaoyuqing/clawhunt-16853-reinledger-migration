"""Dispute freeze, arbitration and hash-linked evidence chain."""
import copy

from . import ReinError
from .common import canonical_hash, is_int


class DisputeBook:
    def __init__(self):
        self._entries = []
        self._head = "GENESIS"
        self._disputes = {}
        self._frozen = set()
        self._awards = {}

    def _append(self, kind, data):
        seq = len(self._entries) + 1
        entry = {"seq": seq, "kind": kind, "data": copy.deepcopy(data), "prev_hash": self._head}
        entry["entry_hash"] = canonical_hash(entry)
        self._entries.append(entry)
        self._head = entry["entry_hash"]
        return copy.deepcopy(entry)

    def open(self, dispute_id, recovery_id, reason, original_amount_cents):
        if dispute_id in self._disputes:
            raise ReinError("DISPUTE_EXISTS", dispute_id)
        if not isinstance(reason, str) or not reason.strip():
            raise ReinError("DISPUTE_BAD_REASON", reason)
        if not is_int(original_amount_cents) or original_amount_cents < 0:
            raise ReinError("AMOUNT_INVALID", original_amount_cents)
        if recovery_id in self._frozen:
            raise ReinError("RECOVERY_ALREADY_FROZEN", recovery_id)
        self._frozen.add(recovery_id)
        self._disputes[dispute_id] = {
            "recovery_id": recovery_id,
            "reason": reason,
            "original_amount_cents": original_amount_cents,
            "status": "OPEN",
            "awarded_cents": None,
        }
        return self._append("OPEN", {
            "dispute_id": dispute_id,
            "recovery_id": recovery_id,
            "reason": reason,
            "original_amount_cents": original_amount_cents,
        })

    def is_frozen(self, recovery_id):
        return recovery_id in self._frozen

    def attempt_settle(self, recovery_id, amount_cents):
        if recovery_id in self._frozen:
            raise ReinError("RECOVERY_FROZEN", recovery_id)
        if not is_int(amount_cents) or amount_cents < 0:
            raise ReinError("AMOUNT_INVALID", amount_cents)
        if recovery_id in self._awards and self._awards[recovery_id] != amount_cents:
            raise ReinError("SETTLEMENT_MISMATCH", "%s: %s != %s" % (recovery_id, amount_cents, self._awards[recovery_id]))
        return True

    def award(self, dispute_id, new_amount_cents, evidence):
        dispute = self._disputes.get(dispute_id)
        if dispute is None:
            raise ReinError("DISPUTE_UNKNOWN", dispute_id)
        if dispute["status"] == "AWARDED":
            raise ReinError("DISPUTE_CLOSED", dispute_id)
        if not is_int(new_amount_cents) or new_amount_cents < 0:
            raise ReinError("AMOUNT_INVALID", new_amount_cents)
        if not isinstance(evidence, dict) or not evidence:
            raise ReinError("DISPUTE_BAD_EVIDENCE", "evidence must be a non-empty dict")
        evidence_copy = copy.deepcopy(evidence)
        recovery_id = dispute["recovery_id"]
        old_amount = dispute["original_amount_cents"]
        dispute["status"] = "AWARDED"
        dispute["awarded_cents"] = new_amount_cents
        self._frozen.discard(recovery_id)
        self._awards[recovery_id] = new_amount_cents
        return self._append("AWARD", {
            "dispute_id": dispute_id,
            "recovery_id": recovery_id,
            "from_cents": old_amount,
            "to_cents": new_amount_cents,
            "evidence": evidence_copy,
        })

    def status(self, dispute_id):
        dispute = self._disputes.get(dispute_id)
        if dispute is None:
            raise ReinError("DISPUTE_UNKNOWN", dispute_id)
        return copy.deepcopy(dispute)

    def entries(self):
        return [copy.deepcopy(e) for e in self._entries]

    def verify_chain(self, entries=None):
        try:
            use_head = entries is None
            chain = self._entries if entries is None else entries
            if not isinstance(chain, list):
                return False
            prev = "GENESIS"
            for index, entry in enumerate(chain):
                if not isinstance(entry, dict):
                    return False
                seq = entry.get("seq")
                if not is_int(seq) or seq != index + 1:
                    return False
                if entry.get("prev_hash") != prev:
                    return False
                if "entry_hash" not in entry:
                    return False
                body = {k: v for k, v in entry.items() if k != "entry_hash"}
                if canonical_hash(body) != entry.get("entry_hash"):
                    return False
                prev = entry["entry_hash"]
            if use_head and prev != self._head:
                return False
            return True
        except Exception:
            return False

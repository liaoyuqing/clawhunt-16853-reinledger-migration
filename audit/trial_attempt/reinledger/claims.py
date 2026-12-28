"""Claim registry and forward-only state machine."""
import copy

from . import ReinError
from .common import is_int

STATES = ("REGISTERED", "ASSESSING", "APPROVED", "SETTLED")
_REQUIRED = ("claim_id", "report_no", "treaty_id", "loss_cents")


class ClaimBook:
    def __init__(self):
        self._claims = {}
        self._reports = {}

    def register(self, claim):
        if not isinstance(claim, dict) or any(k not in claim for k in _REQUIRED):
            raise ReinError("CLAIM_BAD_RECORD", "claim requires %s" % (",".join(_REQUIRED),))
        loss_cents = claim.get("loss_cents")
        if not is_int(loss_cents) or loss_cents < 0:
            raise ReinError("AMOUNT_INVALID", loss_cents)
        claim_id = claim.get("claim_id")
        report_no = claim.get("report_no")
        if claim_id in self._claims:
            raise ReinError("CLAIM_DUPLICATE_ID", claim_id)
        if report_no in self._reports:
            raise ReinError("CLAIM_DUPLICATE_REPORT_NO", report_no)
        record = copy.deepcopy(claim)
        record["state"] = "REGISTERED"
        self._claims[claim_id] = record
        self._reports[report_no] = claim_id
        return copy.deepcopy(record)

    def get(self, claim_id):
        record = self._claims.get(claim_id)
        if record is None:
            raise ReinError("CLAIM_UNKNOWN", claim_id)
        return copy.deepcopy(record)

    def by_report_no(self, report_no):
        claim_id = self._reports.get(report_no)
        if claim_id is None:
            raise ReinError("CLAIM_UNKNOWN", report_no)
        return claim_id

    def count(self):
        return len(self._claims)

    def transition(self, claim_id, new_state):
        record = self._claims.get(claim_id)
        if record is None:
            raise ReinError("CLAIM_UNKNOWN", claim_id)
        if new_state not in STATES:
            raise ReinError("CLAIM_UNKNOWN_STATE", new_state)
        current = record.get("state")
        index = STATES.index(current) if current in STATES else -1
        if index < 0 or index + 1 >= len(STATES) or STATES[index + 1] != new_state:
            raise ReinError("CLAIM_BAD_TRANSITION", "%s->%s" % (current, new_state))
        record["state"] = new_state
        return copy.deepcopy(record)

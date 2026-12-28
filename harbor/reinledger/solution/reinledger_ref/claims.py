"""Claim registry and forward-only state machine."""
from . import ReinError

STATES = ("REGISTERED", "ASSESSING", "APPROVED", "SETTLED")
REQUIRED_FIELDS = ("claim_id", "report_no", "treaty_id", "loss_cents")


class ClaimBook:
    def __init__(self):
        self._claims = {}
        self._report_index = {}

    def register(self, claim):
        if not isinstance(claim, dict):
            raise ReinError("CLAIM_BAD_RECORD", "claim must be a dict")
        for field in REQUIRED_FIELDS:
            if field not in claim:
                raise ReinError("CLAIM_BAD_RECORD", "missing:" + field)
        loss = claim["loss_cents"]
        if not isinstance(loss, int) or isinstance(loss, bool) or loss < 0:
            raise ReinError("AMOUNT_INVALID", "loss_cents")
        claim_id = claim["claim_id"]
        if claim_id in self._claims:
            raise ReinError("CLAIM_DUPLICATE_ID", claim_id)
        report_no = claim["report_no"]
        if report_no in self._report_index:
            raise ReinError("CLAIM_DUPLICATE_REPORT_NO", report_no)
        record = dict(claim)
        record["state"] = "REGISTERED"
        self._claims[claim_id] = record
        self._report_index[report_no] = claim_id
        return dict(record)

    def get(self, claim_id):
        record = self._claims.get(claim_id)
        if record is None:
            raise ReinError("CLAIM_UNKNOWN", claim_id)
        return dict(record)

    def by_report_no(self, report_no):
        claim_id = self._report_index.get(report_no)
        if claim_id is None:
            raise ReinError("CLAIM_UNKNOWN", report_no)
        return claim_id

    def transition(self, claim_id, new_state):
        record = self._claims.get(claim_id)
        if record is None:
            raise ReinError("CLAIM_UNKNOWN", claim_id)
        if new_state not in STATES:
            raise ReinError("CLAIM_UNKNOWN_STATE", str(new_state))
        old_index = STATES.index(record["state"])
        new_index = STATES.index(new_state)
        if new_index != old_index + 1:
            raise ReinError("CLAIM_BAD_TRANSITION", "%s->%s" % (record["state"], new_state))
        record["state"] = new_state
        return dict(record)

    def count(self):
        return len(self._claims)

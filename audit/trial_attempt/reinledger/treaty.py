"""Frozen treaty clause versions with hash-linked lineage."""
import copy

from . import ReinError
from .common import canonical_hash, is_int, require_amount, require_bps

REQUIRED = ("share_bps", "limit_cents", "attachment_cents", "stop_loss_cents")
_AMOUNT_FIELDS = ("limit_cents", "attachment_cents", "stop_loss_cents")


def _validate_clause(clause):
    if not isinstance(clause, dict) or any(k not in clause for k in REQUIRED):
        raise ReinError("TREATY_BAD_CLAUSE", "clause must contain %s" % (",".join(REQUIRED),))
    require_bps(clause["share_bps"], "SHARE_BPS_INVALID")
    for field in _AMOUNT_FIELDS:
        require_amount(clause[field], "AMOUNT_INVALID", field)


class TreatyBook:
    def __init__(self):
        self._records = {}

    def _new_record(self, treaty_id, version, clause, parent_hash):
        record = {
            "treaty_id": treaty_id,
            "version": version,
            "clause": copy.deepcopy(clause),
            "parent_hash": parent_hash,
        }
        record["record_hash"] = canonical_hash(record)
        return record

    def freeze(self, treaty_id, version, clause):
        _validate_clause(clause)
        records = self._records.setdefault(treaty_id, [])
        if any(r["version"] == version for r in records):
            raise ReinError("TREATY_VERSION_EXISTS", str(version))
        expected = len(records) + 1
        if not is_int(version) or version != expected:
            raise ReinError("TREATY_VERSION_GAP", str(version))
        parent_hash = records[-1]["record_hash"] if records else "GENESIS"
        records.append(self._new_record(treaty_id, version, clause, parent_hash))
        return version

    def amend(self, treaty_id, patch):
        records = self._records.get(treaty_id)
        if not records:
            raise ReinError("TREATY_UNKNOWN", treaty_id)
        if not isinstance(patch, dict):
            raise ReinError("TREATY_BAD_FIELD", "patch must be a dict")
        for key in patch:
            if key not in REQUIRED:
                raise ReinError("TREATY_BAD_FIELD", str(key))
        previous = records[-1]
        clause = copy.deepcopy(previous["clause"])
        clause.update(copy.deepcopy(patch))
        _validate_clause(clause)
        new_version = previous["version"] + 1
        record = self._new_record(treaty_id, new_version, clause, previous["record_hash"])
        records.append(record)
        return new_version

    def get(self, treaty_id, version=None):
        records = self._records.get(treaty_id)
        if not records:
            raise ReinError("TREATY_UNKNOWN", treaty_id)
        if version is None:
            return copy.deepcopy(records[-1])
        for record in records:
            if record["version"] == version:
                return copy.deepcopy(record)
        raise ReinError("TREATY_UNKNOWN", "%s@%s" % (treaty_id, version))

    def versions(self, treaty_id):
        records = self._records.get(treaty_id)
        if not records:
            raise ReinError("TREATY_UNKNOWN", treaty_id)
        return [r["version"] for r in records]

    def lineage(self, treaty_id):
        records = self._records.get(treaty_id)
        if not records:
            raise ReinError("TREATY_UNKNOWN", treaty_id)
        return [copy.deepcopy(r) for r in records]

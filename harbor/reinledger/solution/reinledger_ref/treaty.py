"""Treaty clause book: frozen versions are append-only and tamper-evident."""
from . import ReinError
from .common import canonical_hash

REQUIRED = ("share_bps", "limit_cents", "attachment_cents", "stop_loss_cents")
AMOUNTS = ("limit_cents", "attachment_cents", "stop_loss_cents")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_clause(clause):
    if not isinstance(clause, dict):
        raise ReinError("TREATY_BAD_CLAUSE", "clause must be a dict")
    missing = [k for k in REQUIRED if k not in clause]
    if missing:
        raise ReinError("TREATY_BAD_CLAUSE", "missing:" + ",".join(missing))
    bps = clause["share_bps"]
    if not _is_int(bps) or bps < 0 or bps > 10000:
        raise ReinError("SHARE_BPS_INVALID", str(bps))
    for key in AMOUNTS:
        value = clause[key]
        if not _is_int(value) or value < 0:
            raise ReinError("AMOUNT_INVALID", key)


class TreatyBook:
    def __init__(self):
        self._chain = {}

    def _record(self, treaty_id, version, clause, chain):
        record = {"treaty_id": treaty_id, "version": version,
                  "clause": {k: clause[k] for k in REQUIRED},
                  "parent_hash": chain[-1]["record_hash"] if chain else "GENESIS"}
        record["record_hash"] = canonical_hash(record)
        return record

    def freeze(self, treaty_id, version, clause):
        _validate_clause(clause)
        chain = self._chain.setdefault(treaty_id, [])
        if any(r["version"] == version for r in chain):
            raise ReinError("TREATY_VERSION_EXISTS", "%s:v%s" % (treaty_id, version))
        if not chain and version != 1:
            raise ReinError("TREATY_VERSION_GAP", "%s:v%s" % (treaty_id, version))
        if chain and version != chain[-1]["version"] + 1:
            raise ReinError("TREATY_VERSION_GAP", "%s:v%s" % (treaty_id, version))
        chain.append(self._record(treaty_id, version, clause, chain))
        return version

    def amend(self, treaty_id, patch):
        chain = self._chain.get(treaty_id)
        if not chain:
            raise ReinError("TREATY_UNKNOWN", treaty_id)
        unknown = sorted(k for k in patch if k not in REQUIRED)
        if unknown:
            raise ReinError("TREATY_BAD_FIELD", ",".join(unknown))
        new_clause = dict(chain[-1]["clause"])
        new_clause.update(patch)
        _validate_clause(new_clause)
        version = chain[-1]["version"] + 1
        chain.append(self._record(treaty_id, version, new_clause, chain))
        return version

    def get(self, treaty_id, version=None):
        chain = self._chain.get(treaty_id)
        if not chain:
            raise ReinError("TREATY_UNKNOWN", treaty_id)
        if version is None:
            version = chain[-1]["version"]
        for record in chain:
            if record["version"] == version:
                return {"treaty_id": record["treaty_id"], "version": record["version"],
                        "clause": dict(record["clause"]), "parent_hash": record["parent_hash"],
                        "record_hash": record["record_hash"]}
        raise ReinError("TREATY_UNKNOWN", "%s:v%s" % (treaty_id, version))

    def versions(self, treaty_id):
        chain = self._chain.get(treaty_id)
        if not chain:
            raise ReinError("TREATY_UNKNOWN", treaty_id)
        return [r["version"] for r in chain]

    def lineage(self, treaty_id):
        chain = self._chain.get(treaty_id)
        if not chain:
            raise ReinError("TREATY_UNKNOWN", treaty_id)
        return [self.get(treaty_id, r["version"]) for r in chain]

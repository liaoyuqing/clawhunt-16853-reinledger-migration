"""Organization admission: certificate status, role matrix and treaty partitions."""
from . import ReinError

ROLE_ACTIONS = {
    "cedent": {"claim:register", "claim:assess", "recovery:book", "dispute:open", "migrate:run"},
    "reinsurer": {"claim:assess", "net:settle", "dispute:award", "voucher:upgrade"},
    "broker": {"treaty:create", "treaty:amend", "recovery:book"},
    "arbiter": {"dispute:award", "voucher:upgrade", "migrate:run"},
}


def admit(registry, org_id, action, treaty_id, as_of_seq):
    org = registry.get(org_id)
    if org is None:
        raise ReinError("ORG_UNKNOWN", org_id)
    if org.get("status") != "active":
        raise ReinError("ORG_INACTIVE", org_id)
    if action not in ROLE_ACTIONS.get(org.get("role"), set()):
        raise ReinError("ORG_ROLE_DENIED", "%s:%s" % (org_id, action))
    if treaty_id not in org.get("treaties", []):
        raise ReinError("ORG_TREATY_DENIED", "%s:%s" % (org_id, treaty_id))
    if as_of_seq > org.get("cert_expires_seq", -1):
        raise ReinError("ORG_CERT_EXPIRED", org_id)
    return True

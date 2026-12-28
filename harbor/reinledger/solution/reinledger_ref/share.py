"""Premium and claim sharing with deterministic integer-cent rounding."""
from . import ReinError


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_amount(value, name):
    if not _is_int(value) or value < 0:
        raise ReinError("AMOUNT_INVALID", name)
    return value


def _validate_bps(share_bps):
    if not _is_int(share_bps) or share_bps < 0 or share_bps > 10000:
        raise ReinError("SHARE_BPS_INVALID", str(share_bps))
    return share_bps


def premium_share(premium_cents, share_bps):
    _validate_amount(premium_cents, "premium_cents")
    _validate_bps(share_bps)
    return (premium_cents * share_bps + 5000) // 10000


def claim_recovery(loss_cents, clause, stop_loss_used_cents=0):
    _validate_amount(loss_cents, "loss_cents")
    _validate_amount(stop_loss_used_cents, "stop_loss_used_cents")
    _validate_bps(clause["share_bps"])
    for key in ("limit_cents", "attachment_cents", "stop_loss_cents"):
        _validate_amount(clause[key], key)
    if loss_cents <= clause["attachment_cents"]:
        return 0
    excess = loss_cents - clause["attachment_cents"]
    raw = excess * clause["share_bps"] // 10000
    remaining = clause["stop_loss_cents"] - stop_loss_used_cents
    if remaining < 0:
        remaining = 0
    return min(raw, clause["limit_cents"], remaining)

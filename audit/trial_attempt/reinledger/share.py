"""Cession arithmetic in integer cents."""
import copy

from . import ReinError
from .common import require_amount, require_bps


def premium_share(premium_cents, share_bps):
    require_amount(premium_cents, "AMOUNT_INVALID", "premium_cents")
    require_bps(share_bps, "SHARE_BPS_INVALID")
    return (premium_cents * share_bps + 5000) // 10000


def claim_recovery(loss_cents, clause, stop_loss_used_cents=0):
    require_amount(loss_cents, "AMOUNT_INVALID", "loss_cents")
    require_amount(stop_loss_used_cents, "AMOUNT_INVALID", "stop_loss_used_cents")
    if not isinstance(clause, dict):
        raise ReinError("AMOUNT_INVALID", "clause must be a dict")
    share_bps = clause.get("share_bps")
    require_bps(share_bps, "SHARE_BPS_INVALID")
    attachment = clause.get("attachment_cents")
    limit = clause.get("limit_cents")
    stop_loss = clause.get("stop_loss_cents")
    require_amount(attachment, "AMOUNT_INVALID", "attachment_cents")
    require_amount(limit, "AMOUNT_INVALID", "limit_cents")
    require_amount(stop_loss, "AMOUNT_INVALID", "stop_loss_cents")
    if loss_cents <= attachment:
        return 0
    excess = loss_cents - attachment
    raw = excess * share_bps // 10000
    remaining = max(0, stop_loss - stop_loss_used_cents)
    return min(raw, limit, remaining)

"""Aging reserves and reversals."""
import copy

from . import ReinError
from .common import is_int


def aging_bps(age_days):
    if not is_int(age_days) or age_days < 0:
        raise ReinError("RESERVE_BAD_AGE", age_days)
    if age_days <= 30:
        return 10000
    if age_days <= 90:
        return 8000
    if age_days <= 180:
        return 6000
    return 4000


def accrue_reserve(loss_cents, vouchers, age_days):
    if not is_int(loss_cents) or loss_cents < 0:
        raise ReinError("AMOUNT_INVALID", loss_cents)
    bps = aging_bps(age_days)
    paid = 0
    applied = []
    for voucher in (vouchers or []):
        if not isinstance(voucher, dict):
            continue
        if voucher.get("on_chain") is not True:
            continue
        amount = voucher.get("amount_cents")
        if not is_int(amount) or amount < 0:
            raise ReinError("AMOUNT_INVALID", amount)
        paid += amount
        applied.append(voucher.get("voucher_id"))
    outstanding = max(0, loss_cents - paid)
    reserve_cents = outstanding * bps // 10000
    return {
        "reserve_cents": reserve_cents,
        "outstanding_cents": outstanding,
        "bps": bps,
        "applied_vouchers": sorted(applied),
    }


def reverse_reserve(accrual, amount_cents, reason):
    if not is_int(amount_cents) or amount_cents <= 0:
        raise ReinError("RESERVE_BAD_AMOUNT", amount_cents)
    if not isinstance(reason, str) or not reason.strip():
        raise ReinError("RESERVE_BAD_REASON", reason)
    if not isinstance(accrual, dict):
        raise ReinError("AMOUNT_INVALID", "accrual must be a dict")
    reserve_cents = accrual.get("reserve_cents", 0)
    reversed_so_far = accrual.get("reversed_cents", 0)
    new_reversed = reversed_so_far + amount_cents
    if new_reversed > reserve_cents:
        raise ReinError("RESERVE_OVER_REVERSE", "%s>%s" % (new_reversed, reserve_cents))
    result = copy.deepcopy(accrual)
    history = list(result.get("history") or [])
    remaining = reserve_cents - new_reversed
    seq = len(history) + 1
    history.append({"seq": seq, "amount_cents": amount_cents, "reason": reason, "remaining_cents": remaining})
    result["reserve_cents"] = reserve_cents
    result["reversed_cents"] = new_reversed
    result["remaining_cents"] = remaining
    result["seq"] = seq
    result["history"] = history
    return result

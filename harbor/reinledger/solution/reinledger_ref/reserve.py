"""Reserve accrual by claim age with on-chain voucher offsets and traceable reversals."""
from . import ReinError

AGING_SCHEDULE = ((30, 10000), (90, 8000), (180, 6000))
DEFAULT_BPS = 4000


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def aging_bps(age_days):
    if not _is_int(age_days) or age_days < 0:
        raise ReinError("RESERVE_BAD_AGE", str(age_days))
    for limit, bps in AGING_SCHEDULE:
        if age_days <= limit:
            return bps
    return DEFAULT_BPS


def accrue_reserve(loss_cents, vouchers, age_days):
    if not _is_int(loss_cents) or loss_cents < 0:
        raise ReinError("AMOUNT_INVALID", "loss_cents")
    bps = aging_bps(age_days)
    paid = 0
    applied = []
    for voucher in vouchers:
        if voucher.get("on_chain") is True:
            amount = voucher.get("amount_cents")
            if not _is_int(amount) or amount < 0:
                raise ReinError("AMOUNT_INVALID", "voucher.amount_cents")
            paid += amount
            applied.append(voucher.get("voucher_id", ""))
    outstanding = loss_cents - paid
    if outstanding < 0:
        outstanding = 0
    return {"reserve_cents": outstanding * bps // 10000, "outstanding_cents": outstanding,
            "bps": bps, "applied_vouchers": sorted(applied)}


def reverse_reserve(accrual, amount_cents, reason):
    if not _is_int(amount_cents) or amount_cents <= 0:
        raise ReinError("RESERVE_BAD_AMOUNT", str(amount_cents))
    if not isinstance(reason, str) or not reason.strip():
        raise ReinError("RESERVE_BAD_REASON", "reason required")
    accrued = accrual["reserve_cents"]
    reversed_so_far = accrual.get("reversed_cents", 0)
    if reversed_so_far + amount_cents > accrued:
        raise ReinError("RESERVE_OVER_REVERSE", str(amount_cents))
    new_reversed = reversed_so_far + amount_cents
    history = [dict(item) for item in accrual.get("history", [])]
    seq = accrual.get("seq", 0) + 1
    remaining = accrued - new_reversed
    history.append({"seq": seq, "amount_cents": amount_cents, "reason": reason,
                    "remaining_cents": remaining})
    return {"reserve_cents": accrued, "reversed_cents": new_reversed,
            "remaining_cents": remaining, "seq": seq, "history": history}

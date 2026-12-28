"""Net recovery: recovery minus fee, arrears and deposit with deterministic rounding."""
from . import ReinError


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _amount(value, name):
    if not _is_int(value) or value < 0:
        raise ReinError("AMOUNT_INVALID", name)
    return value


def fee_amount(recovery_cents, fee_bps):
    _amount(recovery_cents, "recovery_cents")
    if not _is_int(fee_bps) or fee_bps < 0 or fee_bps > 10000:
        raise ReinError("NET_FEE_INVALID", str(fee_bps))
    return recovery_cents * fee_bps // 10000


def net_recovery(recovery_cents, arrears_cents, deposit_cents, fee_bps=0):
    _amount(recovery_cents, "recovery_cents")
    _amount(arrears_cents, "arrears_cents")
    _amount(deposit_cents, "deposit_cents")
    fee = fee_amount(recovery_cents, fee_bps)
    net = recovery_cents - fee - arrears_cents - deposit_cents
    if net > 0:
        direction = "RECEIVABLE"
    elif net < 0:
        direction = "PAYABLE"
    else:
        direction = "NIL"
    return {"fee_cents": fee, "net_cents": net, "abs_cents": abs(net), "direction": direction}

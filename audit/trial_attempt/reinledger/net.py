"""Net recovery arithmetic."""
from . import ReinError
from .common import is_int


def fee_amount(recovery_cents, fee_bps):
    if not is_int(recovery_cents) or recovery_cents < 0:
        raise ReinError("AMOUNT_INVALID", recovery_cents)
    if not is_int(fee_bps) or fee_bps < 0 or fee_bps > 10000:
        raise ReinError("NET_FEE_INVALID", fee_bps)
    return recovery_cents * fee_bps // 10000


def net_recovery(recovery_cents, arrears_cents, deposit_cents, fee_bps=0):
    for name, value in (("recovery_cents", recovery_cents), ("arrears_cents", arrears_cents),
                        ("deposit_cents", deposit_cents)):
        if not is_int(value) or value < 0:
            raise ReinError("AMOUNT_INVALID", "%s=%r" % (name, value))
    fee_cents = fee_amount(recovery_cents, fee_bps)
    net = recovery_cents - fee_cents - arrears_cents - deposit_cents
    if net > 0:
        direction = "RECEIVABLE"
    elif net < 0:
        direction = "PAYABLE"
    else:
        direction = "NIL"
    return {"fee_cents": fee_cents, "net_cents": net, "abs_cents": abs(net), "direction": direction}

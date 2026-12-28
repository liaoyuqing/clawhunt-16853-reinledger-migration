"""ReinLedger migration engine."""


class ReinError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code = code
        self.detail = str(detail)


from .common import canonical_hash, canonical_json, is_int  # noqa: E402
from .orgs import ROLE_ACTIONS, admit  # noqa: E402
from .treaty import REQUIRED, TreatyBook  # noqa: E402
from .share import claim_recovery, premium_share  # noqa: E402
from .claims import STATES, ClaimBook  # noqa: E402
from .reserve import accrue_reserve, aging_bps, reverse_reserve  # noqa: E402
from .net import fee_amount, net_recovery  # noqa: E402
from .recon import reconcile  # noqa: E402
from .dispute import DisputeBook  # noqa: E402
from .batch import SettlementEngine  # noqa: E402
from .migration import (  # noqa: E402
    FLOW_MAP,
    STATE_CLASS,
    balance_check,
    build_ledger,
    camel_case,
    dual_run,
    map_state,
    map_tx,
    migrate,
    migrate_from_disk,
    render_kotlin,
    verify_vouchers,
)

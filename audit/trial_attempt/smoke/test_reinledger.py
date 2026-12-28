"""Smoke checks for the reinledger package (stdlib only)."""
import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TRIAL = os.path.dirname(HERE)
APP = os.path.join(TRIAL, "app")
sys.path.insert(0, APP)

from reinledger import ReinError
from reinledger.common import canonical_hash, canonical_json
from reinledger.orgs import ROLE_ACTIONS, admit
from reinledger.treaty import REQUIRED, TreatyBook
from reinledger.share import claim_recovery, premium_share
from reinledger.claims import STATES, ClaimBook
from reinledger.reserve import accrue_reserve, aging_bps, reverse_reserve
from reinledger.net import fee_amount, net_recovery
from reinledger.recon import reconcile
from reinledger.dispute import DisputeBook
from reinledger.batch import SettlementEngine
from reinledger import migration as mig

CHECKS = []


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    CHECKS.append(message)


def expect_code(code, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ReinError as exc:
        check(exc.code == code, "expected %s got %s" % (code, exc.code))
        return exc
    raise AssertionError("expected ReinError %s, nothing raised" % (code,))


def test_common():
    check(canonical_json({"b": 1, "a": [1, 2]}) == "{\"a\":[1,2],\"b\":1}", "canonical_json compact sorted")
    check(canonical_json({"x": "\u00e9"}) == "{\"x\":\"\u00e9\"}", "canonical_json keeps unicode")
    check(canonical_hash({"a": 1}) == hashlib.sha256(b"{\"a\":1}").hexdigest(), "canonical_hash sha256 utf8")


def test_orgs():
    registry = {
        "CED-01": {"role": "cedent", "status": "active", "cert_expires_seq": 100, "treaties": ["T-1"]},
        "RE-01": {"role": "reinsurer", "status": "suspended", "cert_expires_seq": 100, "treaties": ["T-1"]},
        "BRK-01": {"role": "broker", "status": "active", "cert_expires_seq": 50, "treaties": ["T-2"]},
    }
    check(admit(registry, "CED-01", "claim:register", "T-1", 100) is True, "admit equality expiry valid")
    check(admit(registry, "BRK-01", "treaty:create", "T-2", 0) is True, "admit broker create")
    expect_code("ORG_UNKNOWN", admit, registry, "NOPE", "claim:register", "T-1", 1)
    expect_code("ORG_INACTIVE", admit, registry, "RE-01", "net:settle", "T-1", 1)
    expect_code("ORG_ROLE_DENIED", admit, registry, "CED-01", "treaty:create", "T-1", 1)
    expect_code("ORG_TREATY_DENIED", admit, registry, "CED-01", "claim:register", "T-2", 1)
    expect_code("ORG_CERT_EXPIRED", admit, registry, "CED-01", "claim:register", "T-1", 101)
    check(ROLE_ACTIONS["arbiter"] == {"dispute:award", "voucher:upgrade", "migrate:run"}, "ROLE_ACTIONS arbiter")
    check(ROLE_ACTIONS["reinsurer"] == {"claim:assess", "net:settle", "dispute:award", "voucher:upgrade"}, "ROLE_ACTIONS reinsurer")


def test_treaty():
    book = TreatyBook()
    clause = {"share_bps": 3750, "limit_cents": 9000000, "attachment_cents": 100000, "stop_loss_cents": 25000000}
    check(REQUIRED == ("share_bps", "limit_cents", "attachment_cents", "stop_loss_cents"), "REQUIRED")
    check(book.freeze("T-1", 1, clause) == 1, "freeze returns version")
    clause["share_bps"] = 1
    rec1 = book.get("T-1")
    check(rec1["clause"]["share_bps"] == 3750, "freeze copies caller clause")
    check(rec1["parent_hash"] == "GENESIS", "v1 parent GENESIS")
    body = {k: v for k, v in rec1.items() if k != "record_hash"}
    check(rec1["record_hash"] == canonical_hash(body), "record hash canonical")
    expect_code("TREATY_VERSION_EXISTS", book.freeze, "T-1", 1, {"share_bps": 1, "limit_cents": 1, "attachment_cents": 1, "stop_loss_cents": 1})
    expect_code("TREATY_VERSION_GAP", book.freeze, "T-1", 3, {"share_bps": 1, "limit_cents": 1, "attachment_cents": 1, "stop_loss_cents": 1})
    expect_code("TREATY_VERSION_GAP", book.freeze, "T-NEW", 2, {"share_bps": 1, "limit_cents": 1, "attachment_cents": 1, "stop_loss_cents": 1})
    expect_code("TREATY_BAD_CLAUSE", book.freeze, "T-X", 1, {"share_bps": 1})
    expect_code("TREATY_BAD_CLAUSE", book.freeze, "T-X", 1, None)
    expect_code("SHARE_BPS_INVALID", book.freeze, "T-X", 1, {"share_bps": 10001, "limit_cents": 1, "attachment_cents": 1, "stop_loss_cents": 1})
    expect_code("SHARE_BPS_INVALID", book.freeze, "T-X", 1, {"share_bps": True, "limit_cents": 1, "attachment_cents": 1, "stop_loss_cents": 1})
    expect_code("AMOUNT_INVALID", book.freeze, "T-X", 1, {"share_bps": 1, "limit_cents": -1, "attachment_cents": 1, "stop_loss_cents": 1})
    expect_code("AMOUNT_INVALID", book.freeze, "T-X", 1, {"share_bps": 1, "limit_cents": True, "attachment_cents": 1, "stop_loss_cents": 1})
    check(book.versions("T-1") == [1], "versions")
    expect_code("TREATY_UNKNOWN", book.amend, "NOPE", {"share_bps": 1})
    expect_code("TREATY_BAD_FIELD", book.amend, "T-1", {"bogus": 1})
    expect_code("TREATY_BAD_FIELD", book.amend, "T-1", ["share_bps"])
    expect_code("AMOUNT_INVALID", book.amend, "T-1", {"limit_cents": -5})
    expect_code("SHARE_BPS_INVALID", book.amend, "T-1", {"share_bps": 10001})
    check(book.amend("T-1", {"share_bps": 4000, "limit_cents": 500}) == 2, "amend new version")
    rec2 = book.get("T-1")
    check(rec2["version"] == 2 and rec2["parent_hash"] == rec1["record_hash"], "v2 parent link")
    check(rec2["clause"]["share_bps"] == 4000 and rec2["clause"]["limit_cents"] == 500 and rec2["clause"]["attachment_cents"] == 100000, "amend merges patch")
    check(book.get("T-1", 1) == rec1, "v1 unchanged after amend")
    lineage = book.lineage("T-1")
    check([r["version"] for r in lineage] == [1, 2], "lineage versions")
    check(lineage[1]["parent_hash"] == lineage[0]["record_hash"], "lineage parent link")
    lineage[0]["clause"]["share_bps"] = 9999
    check(book.get("T-1", 1)["clause"]["share_bps"] == 3750, "lineage returns copies")
    rec1b = book.get("T-1", 1)
    rec1b["clause"]["limit_cents"] = 7
    check(book.get("T-1", 1)["clause"]["limit_cents"] == 9000000, "get returns copies")
    expect_code("TREATY_UNKNOWN", book.get, "T-1", 99)
    expect_code("TREATY_UNKNOWN", book.get, "NOPE")
    expect_code("TREATY_UNKNOWN", book.versions, "NOPE")
    expect_code("TREATY_UNKNOWN", book.lineage, "NOPE")


def test_share():
    check(premium_share(1, 5000) == 1, "premium half-up")
    check(premium_share(10000, 3333) == 3333, "premium floor-shift")
    check(premium_share(0, 10000) == 0, "premium zero")
    expect_code("AMOUNT_INVALID", premium_share, -1, 1)
    expect_code("AMOUNT_INVALID", premium_share, True, 1)
    expect_code("SHARE_BPS_INVALID", premium_share, 1, 10001)
    expect_code("SHARE_BPS_INVALID", premium_share, 1, True)
    clause = {"share_bps": 5000, "limit_cents": 1000, "attachment_cents": 500, "stop_loss_cents": 2000}
    check(claim_recovery(500, clause) == 0, "loss at attachment -> 0")
    check(claim_recovery(501, clause) == 0, "raw floor to 0")
    check(claim_recovery(2500, clause) == 1000, "raw exactly limit")
    check(claim_recovery(2500, clause, 1500) == 500, "stop loss remaining caps")
    check(claim_recovery(2500, clause, 2500) == 0, "stop loss exhausted")
    check(claim_recovery(10000, clause) == 1000, "limit caps")
    check(claim_recovery(10000, clause, 10) == 1000, "limit still caps")
    expect_code("AMOUNT_INVALID", claim_recovery, -1, clause)
    expect_code("AMOUNT_INVALID", claim_recovery, 100, clause, -1)
    expect_code("AMOUNT_INVALID", claim_recovery, True, clause)
    bad_clause = dict(clause)
    bad_clause["share_bps"] = 10001
    expect_code("SHARE_BPS_INVALID", claim_recovery, 1000, bad_clause)
    bad_clause = dict(clause)
    bad_clause["limit_cents"] = True
    expect_code("AMOUNT_INVALID", claim_recovery, 1000, bad_clause)
    bad_clause = dict(clause)
    bad_clause["attachment_cents"] = -1
    expect_code("AMOUNT_INVALID", claim_recovery, 1000, bad_clause)


def test_claims():
    check(STATES == ("REGISTERED", "ASSESSING", "APPROVED", "SETTLED"), "STATES")
    book = ClaimBook()
    expect_code("CLAIM_BAD_RECORD", book.register, {"claim_id": "C1"})
    expect_code("CLAIM_BAD_RECORD", book.register, None)
    expect_code("AMOUNT_INVALID", book.register, {"claim_id": "C1", "report_no": "R1", "treaty_id": "T1", "loss_cents": -1})
    expect_code("AMOUNT_INVALID", book.register, {"claim_id": "C1", "report_no": "R1", "treaty_id": "T1", "loss_cents": True})
    claim = {"claim_id": "C1", "report_no": "R1", "treaty_id": "T1", "loss_cents": 100}
    rec = book.register(claim)
    check(rec["state"] == "REGISTERED" and claim == {"claim_id": "C1", "report_no": "R1", "treaty_id": "T1", "loss_cents": 100}, "register copies and adds state")
    rec["state"] = "SETTLED"
    check(book.get("C1")["state"] == "REGISTERED", "get returns copies")
    check(book.count() == 1, "count")
    check(book.by_report_no("R1") == "C1", "by_report_no")
    expect_code("CLAIM_DUPLICATE_ID", book.register, {"claim_id": "C1", "report_no": "R2", "treaty_id": "T1", "loss_cents": 1})
    expect_code("CLAIM_DUPLICATE_REPORT_NO", book.register, {"claim_id": "C2", "report_no": "R1", "treaty_id": "T1", "loss_cents": 1})
    expect_code("CLAIM_UNKNOWN", book.get, "NOPE")
    expect_code("CLAIM_UNKNOWN", book.by_report_no, "NOPE")
    expect_code("CLAIM_UNKNOWN", book.transition, "NOPE", "ASSESSING")
    expect_code("CLAIM_UNKNOWN_STATE", book.transition, "C1", "BOGUS")
    expect_code("CLAIM_BAD_TRANSITION", book.transition, "C1", "APPROVED")
    expect_code("CLAIM_BAD_TRANSITION", book.transition, "C1", "REGISTERED")
    check(book.transition("C1", "ASSESSING")["state"] == "ASSESSING", "transition to ASSESSING")
    expect_code("CLAIM_BAD_TRANSITION", book.transition, "C1", "REGISTERED")
    expect_code("CLAIM_BAD_TRANSITION", book.transition, "C1", "SETTLED")
    check(book.transition("C1", "APPROVED")["state"] == "APPROVED", "transition to APPROVED")
    check(book.transition("C1", "SETTLED")["state"] == "SETTLED", "transition to SETTLED")
    expect_code("CLAIM_BAD_TRANSITION", book.transition, "C1", "SETTLED")
    expect_code("CLAIM_UNKNOWN", book.transition, "NOPE", "BOGUS")


def test_reserve():
    check(aging_bps(0) == 10000 and aging_bps(30) == 10000, "aging <=30")
    check(aging_bps(31) == 8000 and aging_bps(90) == 8000, "aging <=90")
    check(aging_bps(91) == 6000 and aging_bps(180) == 6000, "aging <=180")
    check(aging_bps(181) == 4000 and aging_bps(9999) == 4000, "aging >180")
    for bad in (-1, True, 1.5, "3", None):
        expect_code("RESERVE_BAD_AGE", aging_bps, bad)
    vouchers = [
        {"voucher_id": "V2", "amount_cents": 10000, "on_chain": True},
        {"voucher_id": "V1", "amount_cents": 5000, "on_chain": True},
        {"voucher_id": "V3", "amount_cents": 999999, "on_chain": False},
        {"voucher_id": "V0", "amount_cents": 7, "on_chain": 1},
    ]
    accrual = accrue_reserve(100000, vouchers, 31)
    check(accrual == {"reserve_cents": 68000, "outstanding_cents": 85000, "bps": 8000, "applied_vouchers": ["V1", "V2"]}, "accrue reserve only on_chain True")
    check(accrue_reserve(100000, [{"voucher_id": "VX", "amount_cents": 500000, "on_chain": True}], 0)["reserve_cents"] == 0, "overpaid outstanding floor 0")
    check(accrue_reserve(100000, [], 30)["reserve_cents"] == 100000, "accrue no vouchers")
    expect_code("AMOUNT_INVALID", accrue_reserve, -1, [], 0)
    expect_code("AMOUNT_INVALID", accrue_reserve, True, [], 0)
    expect_code("RESERVE_BAD_AGE", accrue_reserve, 100, [], -1)
    expect_code("AMOUNT_INVALID", accrue_reserve, 100, [{"voucher_id": "V", "amount_cents": -1, "on_chain": True}], 0)
    expect_code("AMOUNT_INVALID", accrue_reserve, 100, [{"voucher_id": "V", "amount_cents": True, "on_chain": True}], 0)
    before = copy.deepcopy(accrual)
    r1 = reverse_reserve(accrual, 20000, "release")
    check(accrual == before, "reverse does not mutate input")
    check(r1["reserve_cents"] == 68000 and r1["reversed_cents"] == 20000 and r1["remaining_cents"] == 48000 and r1["seq"] == 1, "reverse first totals")
    check(r1["history"] == [{"seq": 1, "amount_cents": 20000, "reason": "release", "remaining_cents": 48000}], "reverse history entry")
    check(r1["outstanding_cents"] == 85000 and r1["bps"] == 8000 and r1["applied_vouchers"] == ["V1", "V2"], "reverse keeps accrual fields")
    r2 = reverse_reserve(r1, 48000, "final")
    check(r2["reversed_cents"] == 68000 and r2["remaining_cents"] == 0 and r2["seq"] == 2 and len(r2["history"]) == 2, "reverse second totals")
    check(r2["history"][1] == {"seq": 2, "amount_cents": 48000, "reason": "final", "remaining_cents": 0}, "reverse second history entry")
    check(len(r1["history"]) == 1, "reverse chained does not mutate previous")
    expect_code("RESERVE_OVER_REVERSE", reverse_reserve, r2, 1, "too much")
    for bad in (0, -1, True, 1.5, "5"):
        expect_code("RESERVE_BAD_AMOUNT", reverse_reserve, accrual, bad, "x")
    for bad in ("", "   ", None, 5):
        expect_code("RESERVE_BAD_REASON", reverse_reserve, accrual, 1, bad)


def test_net():
    check(fee_amount(1000000, 25) == 2500, "fee floor")
    check(fee_amount(0, 10000) == 0 and fee_amount(3, 10000) == 3, "fee edge")
    expect_code("AMOUNT_INVALID", fee_amount, -1, 0)
    expect_code("AMOUNT_INVALID", fee_amount, True, 0)
    expect_code("NET_FEE_INVALID", fee_amount, 100, 10001)
    expect_code("NET_FEE_INVALID", fee_amount, 100, -1)
    expect_code("NET_FEE_INVALID", fee_amount, 100, True)
    r = net_recovery(10000, 1000, 500, 100)
    check(r == {"fee_cents": 100, "net_cents": 8400, "abs_cents": 8400, "direction": "RECEIVABLE"}, "net receivable")
    r = net_recovery(1000, 600, 400, 0)
    check(r == {"fee_cents": 0, "net_cents": 0, "abs_cents": 0, "direction": "NIL"}, "net nil")
    r = net_recovery(100, 500, 0, 0)
    check(r == {"fee_cents": 0, "net_cents": -400, "abs_cents": 400, "direction": "PAYABLE"}, "net payable")
    check(net_recovery(1000, 0, 0)["fee_cents"] == 0, "net default fee_bps 0")
    expect_code("AMOUNT_INVALID", net_recovery, -1, 0, 0)
    expect_code("AMOUNT_INVALID", net_recovery, 1, True, 0)
    expect_code("AMOUNT_INVALID", net_recovery, 1, 0, "0")
    expect_code("NET_FEE_INVALID", net_recovery, 1, 0, 0, 10001)


def test_recon():
    policy = [{"key": "K1", "amount_cents": 100}, {"key": "K2", "amount_cents": 100}, {"key": "K3", "amount_cents": 100},
              {"key": "K4", "amount_cents": 70}, {"key": "K5", "amount_cents": 10}, {"key": "K6", "amount_cents": 10},
              {"key": "K7", "amount_cents": 10}, {"key": "K9", "amount_cents": 5}]
    ledger = [{"key": "K1", "amount_cents": 100}, {"key": "K2", "amount_cents": 100}, {"key": "K3", "amount_cents": 80},
              {"key": "K4", "amount_cents": 100}, {"key": "K5", "amount_cents": 20}, {"key": "K6", "amount_cents": 20},
              {"key": "K8", "amount_cents": 10}, {"key": "K10", "amount_cents": 5}]
    bank = [{"key": "K1", "amount_cents": 100}, {"key": "K2", "amount_cents": 90}, {"key": "K3", "amount_cents": 100},
            {"key": "K4", "amount_cents": 100}, {"key": "K5", "amount_cents": 30}, {"key": "K7", "amount_cents": 20},
            {"key": "K8", "amount_cents": 20}, {"key": "K11", "amount_cents": 5}]
    result = reconcile(policy, ledger, bank)
    check(result["matched"] == 1, "recon matched count")
    kinds = {d["key"]: d["kind"] for d in result["differences"]}
    check(kinds == {"K2": "BANK_DIFF", "K3": "LEDGER_DIFF", "K4": "POLICY_DIFF", "K5": "TRIPLE_DIFF",
                    "K6": "MISSING_BANK", "K7": "MISSING_LEDGER", "K8": "MISSING_POLICY",
                    "K9": "INCOMPLETE", "K10": "INCOMPLETE", "K11": "INCOMPLETE"}, "recon kinds")
    check([d["key"] for d in result["differences"]] == sorted(d["key"] for d in result["differences"]), "recon sorted keys")
    by_key = {d["key"]: d for d in result["differences"]}
    check(by_key["K5"]["policy_cents"] == 10 and by_key["K5"]["ledger_cents"] == 20 and by_key["K5"]["bank_cents"] == 30 and by_key["K5"]["parked_cents"] == -20, "recon triple values")
    check(by_key["K6"]["policy_cents"] == 10 and by_key["K6"]["ledger_cents"] == 20 and by_key["K6"]["bank_cents"] is None and by_key["K6"]["parked_cents"] == 10, "recon missing bank row")
    check(by_key["K7"]["policy_cents"] == 10 and by_key["K7"]["ledger_cents"] is None and by_key["K7"]["bank_cents"] == 20 and by_key["K7"]["parked_cents"] == -10, "recon missing ledger row")
    check(by_key["K8"]["policy_cents"] is None and by_key["K8"]["ledger_cents"] == 10 and by_key["K8"]["bank_cents"] == 20 and by_key["K8"]["parked_cents"] == -20, "recon missing policy row")
    check(by_key["K9"]["parked_cents"] == 5 and by_key["K10"]["parked_cents"] == 0 and by_key["K11"]["parked_cents"] == -5, "recon incomplete parked")
    check(result["parked_cents"] == 10 + 0 + 30 + 20 + 10 + 10 + 20 + 5 + 0 + 5, "recon parked abs sum")
    expect_code("RECON_DUPLICATE_KEY", reconcile, [{"key": "A", "amount_cents": 1}, {"key": "A", "amount_cents": 2}], [], [])
    expect_code("AMOUNT_INVALID", reconcile, [{"key": "A", "amount_cents": True}], [], [])
    expect_code("AMOUNT_INVALID", reconcile, [], [{"key": "A", "amount_cents": 1.5}], [])
    expect_code("AMOUNT_INVALID", reconcile, [], [], [{"key": "A"}])


def test_dispute():
    book = DisputeBook()
    check(book.verify_chain() is True and book.entries() == [], "empty dispute chain verifies")
    entry = book.open("D1", "R1", "late voucher", 5000)
    check(entry["seq"] == 1 and entry["kind"] == "OPEN" and entry["prev_hash"] == "GENESIS", "open entry header")
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    check(entry["entry_hash"] == canonical_hash(body), "open entry hash")
    check(book.is_frozen("R1") is True and book.is_frozen("R2") is False, "open freezes recovery")
    expect_code("DISPUTE_EXISTS", book.open, "D1", "R9", "reason", 1)
    expect_code("DISPUTE_BAD_REASON", book.open, "D2", "R2", "  ", 1)
    expect_code("DISPUTE_BAD_REASON", book.open, "D2", "R2", None, 1)
    expect_code("AMOUNT_INVALID", book.open, "D2", "R2", "reason", True)
    expect_code("AMOUNT_INVALID", book.open, "D2", "R2", "reason", -1)
    expect_code("RECOVERY_ALREADY_FROZEN", book.open, "D2", "R1", "reason", 1)
    expect_code("RECOVERY_FROZEN", book.attempt_settle, "R1", 5000)
    expect_code("AMOUNT_INVALID", book.attempt_settle, "R2", -1)
    check(book.attempt_settle("R2", 0) is True, "settle unfrozen ok")
    expect_code("DISPUTE_UNKNOWN", book.award, "NOPE", 1, {"e": 1})
    expect_code("AMOUNT_INVALID", book.award, "D1", True, {"e": 1})
    expect_code("AMOUNT_INVALID", book.award, "D1", -1, {"e": 1})
    expect_code("DISPUTE_BAD_EVIDENCE", book.award, "D1", 4000, {})
    expect_code("DISPUTE_BAD_EVIDENCE", book.award, "D1", 4000, None)
    expect_code("DISPUTE_BAD_EVIDENCE", book.award, "D1", 4000, [1])
    st = book.status("D1")
    check(st == {"recovery_id": "R1", "reason": "late voucher", "original_amount_cents": 5000, "status": "OPEN", "awarded_cents": None}, "status open")
    award_entry = book.award("D1", 4000, {"doc": "arb-1"})
    check(award_entry["seq"] == 2 and award_entry["kind"] == "AWARD" and award_entry["prev_hash"] == entry["entry_hash"], "award entry header")
    check(award_entry["data"] == {"dispute_id": "D1", "recovery_id": "R1", "from_cents": 5000, "to_cents": 4000, "evidence": {"doc": "arb-1"}}, "award entry data")
    check(book.is_frozen("R1") is False, "award unfreezes")
    st = book.status("D1")
    check(st["status"] == "AWARDED" and st["awarded_cents"] == 4000, "status awarded")
    st["status"] = "OPEN"
    check(book.status("D1")["status"] == "AWARDED", "status returns copies")
    expect_code("DISPUTE_CLOSED", book.award, "D1", 4000, {"doc": "again"})
    check(book.attempt_settle("R1", 4000) is True, "settle at awarded amount")
    expect_code("SETTLEMENT_MISMATCH", book.attempt_settle, "R1", 3999)
    expect_code("DISPUTE_UNKNOWN", book.status, "NOPE")
    entries = book.entries()
    check(len(entries) == 2 and book.verify_chain() is True and book.verify_chain(entries) is True, "chain verifies")
    check(book.verify_chain(entries[:1]) is True, "prefix chain verifies when passed explicitly")
    entries[0]["data"]["original_amount_cents"] = 1
    check(book.verify_chain(entries) is False, "tampered data fails")
    check(book.verify_chain() is True, "tampered copy does not affect internal chain")
    direct = book.entries()
    direct[1]["prev_hash"] = "GENESIS"
    check(book.verify_chain(direct) is False, "tampered prev_hash fails")
    direct = book.entries()
    direct[1]["seq"] = 3
    check(book.verify_chain(direct) is False, "tampered seq fails")
    direct = book.entries()
    direct[0] = {"seq": 1, "kind": "OPEN", "data": {}, "prev_hash": "GENESIS"}
    check(book.verify_chain(direct) is False, "missing entry_hash fails")
    book._entries.pop()
    check(book.verify_chain() is False, "head mismatch fails")


def test_batch():
    for bad in (0, -1, True, 1.5, "6"):
        expect_code("BATCH_BAD_DEPTH", SettlementEngine, bad)
    check(SettlementEngine(1).confirmation_depth == 1, "depth 1 valid")
    engine = SettlementEngine(2)
    e1 = [{"account": "A", "amount_cents": 100}, {"account": "B", "amount_cents": -30}]
    r = engine.settle("B1", 1, e1)
    check(r == {"batch_id": "B1", "seq": 1, "height": 1, "replayed": False, "balances": {"A": 100, "B": -30}}, "settle first block")
    check(engine.balances() == {"A": 100, "B": -30}, "balances first")
    check(engine.confirmations(1) == 1 and engine.confirmations(0) == 0 and engine.confirmations(2) == 0 and engine.confirmations("1") == 0, "confirmations single block")
    r = engine.settle("B1", 1, copy.deepcopy(e1))
    check(r["height"] == 1 and r["replayed"] is True and r["balances"] == {"A": 100, "B": -30}, "replay identical")
    check(len(engine.block_hashes()) == 1, "replay adds no block")
    expect_code("BATCH_CONFLICT", engine.settle, "B1", 1, [{"account": "A", "amount_cents": 101}])
    expect_code("BATCH_CONFLICT", engine.settle, "B1", 2, e1)
    for bad in ("", None, 5):
        expect_code("BATCH_BAD_ID", engine.settle, bad, 2, [])
    for bad in (True, "2", 2.0, None):
        expect_code("SEQ_INVALID", engine.settle, "BX", bad, [])
    expect_code("BATCH_BAD_ENTRY", engine.settle, "BX", 2, "nope")
    expect_code("BATCH_BAD_ENTRY", engine.settle, "BX", 2, ["nope"])
    expect_code("BATCH_BAD_ENTRY", engine.settle, "BX", 2, [{"account": "", "amount_cents": 1}])
    expect_code("BATCH_BAD_ENTRY", engine.settle, "BX", 2, [{"account": "A", "amount_cents": True}])
    expect_code("BATCH_BAD_ENTRY", engine.settle, "BX", 2, [{"account": "A"}])
    expect_code("SEQ_GAP", engine.settle, "BX", 3, [])
    expect_code("SEQ_STALE", engine.settle, "BX", 0, [])
    e2 = [{"account": "A", "amount_cents": 50}]
    r = engine.settle("B2", 2, e2)
    check(r["height"] == 2 and r["replayed"] is False and r["balances"] == {"A": 150, "B": -30}, "settle second block")
    hashes = engine.block_hashes()
    check(len(hashes) == 2, "two block hashes")
    expected_block2 = {"height": 2, "seq": 2, "batch_id": "B2", "entries": e2, "prev_hash": hashes[0]}
    check(hashes[1] == canonical_hash(expected_block2), "block hash canonical")
    r = engine.settle("B3", 3, [{"account": "C", "amount_cents": 5}])
    check(r["height"] == 3 and engine.balances() == {"A": 150, "B": -30, "C": 5}, "settle third block")
    check(engine.confirmations(1) == 3 and engine.confirmations(2) == 2 and engine.confirmations(3) == 1, "confirmations tip math")
    expect_code("SEQ_STALE", engine.settle, "BX", 2, [])
    expect_code("ROLLBACK_BAD_HEIGHT", engine.rollback_to, 0)
    expect_code("ROLLBACK_BAD_HEIGHT", engine.rollback_to, 3)
    expect_code("ROLLBACK_BAD_HEIGHT", engine.rollback_to, 4)
    expect_code("ROLLBACK_BAD_HEIGHT", engine.rollback_to, True)
    rb = engine.rollback_to(1)
    check(rb == {"rolled_back": ["B2", "B3"], "tip_height": 1, "balances": {"A": 100, "B": -30}}, "rollback to height 1")
    check(len(engine.block_hashes()) == 1 and engine.confirmations(2) == 0, "rollback truncates blocks")
    check(engine.settle("B1", 1, e1)["replayed"] is True, "kept batch still replays")
    e2b = [{"account": "A", "amount_cents": 999}]
    r = engine.settle("B2", 2, e2b)
    check(r["height"] == 2 and r["replayed"] is False and r["balances"] == {"A": 1099, "B": -30}, "rolled-back batch id can be reused with different content")
    check(len(engine.block_hashes()) == 2, "replacement block appended")
    deep = SettlementEngine(1)
    for i in range(1, 5):
        deep.settle("D%d" % i, i, [{"account": "A", "amount_cents": i}])
    expect_code("ROLLBACK_TOO_DEEP", deep.rollback_to, 1)
    expect_code("ROLLBACK_TOO_DEEP", deep.rollback_to, 2)
    rb = deep.rollback_to(3)
    check(rb["rolled_back"] == ["D4"] and rb["tip_height"] == 3 and rb["balances"] == {"A": 6}, "depth-1 rollback of one block")


def test_migration_units(legacy):
    check(mig.camel_case("share_bps") == "shareBps", "camel case share_bps")
    check(mig.camel_case("treaty_id") == "treatyId", "camel case treaty_id")
    check(mig.camel_case("a") == "a" and mig.camel_case("a_b_c") == "aBC" and mig.camel_case("alreadyCamel") == "alreadyCamel", "camel case misc")
    entry = {"address": "claim:0009", "seq": 9, "state_type": "claim",
             "payload": {"participants": ["RE-01", "CED-01"], "claim_id": "C1", "loss_cents": 10, "age_days": 5, "xtra_field": True}}
    st = mig.map_state(entry)
    check(st["state_class"] == "ReinClaimState" and st["external_id"] == "claim:0009#9" and st["legacy_address"] == "claim:0009" and st["legacy_seq"] == 9 and st["state_type"] == "claim", "map_state core fields")
    check(st["treaty_id"] == "GLOBAL", "map_state treaty default GLOBAL")
    check(st["participants"] == ["CED-01", "RE-01"], "map_state participants sorted")
    check(st["fields"] == {"ageDays": 5, "claimId": "C1", "lossCents": 10, "xtraField": True}, "map_state fields camel")
    check(list(st["fields"]) == sorted(st["fields"]), "map_state fields key order sorted")
    expect_code("MIGRATION_UNKNOWN_STATE", mig.map_state, {"address": "x", "seq": 1, "state_type": "bogus", "payload": {}})
    tx = {"tx_id": "TX-9", "seq": 9, "family": "netd", "action": "settle_net", "state_type": "net", "address": "net:0009", "amount_cents": 0, "debit_account": "A", "credit_account": "B"}
    mapped = mig.map_tx(tx)
    check(mapped == {"flow": "NetSettlementFlow", "tx_id": "TX-9", "seq": 9, "state_class": "ReinNetState", "external_id": "net:0009#9", "debit_account": None, "credit_account": None, "amount_cents": 0}, "map_tx zero amount nulls accounts")
    tx2 = dict(tx)
    tx2["amount_cents"] = 25
    check(mig.map_tx(tx2)["debit_account"] == "A" and mig.map_tx(tx2)["credit_account"] == "B", "map_tx posting keeps accounts")
    tx2["action"] = "bogus"
    expect_code("MIGRATION_UNKNOWN_FLOW", mig.map_tx, tx2)
    tx2 = dict(tx)
    tx2["state_type"] = "bogus"
    expect_code("MIGRATION_UNKNOWN_STATE", mig.map_tx, tx2)
    ledger = mig.build_ledger(legacy)
    check(len(ledger["states"]) == 55 and len(ledger["flows"]) == 55, "build_ledger counts")
    check(set(ledger) == {"states", "flows", "opening_balances", "height", "merkle_root"}, "build_ledger keys")
    seqs = [(s["legacy_seq"], s["legacy_address"]) for s in ledger["states"]]
    check(seqs == sorted(seqs), "states sorted by seq,address")
    check([f["seq"] for f in ledger["flows"]] == sorted(f["seq"] for f in ledger["flows"]), "flows sorted by seq")
    check(ledger["opening_balances"] == legacy["meta"]["opening_balances"] and ledger["opening_balances"] is not legacy["meta"]["opening_balances"], "opening balances copied")
    check(ledger["height"] == 55 and ledger["merkle_root"] == legacy["meta"]["merkle_root"], "ledger height/merkle")
    bal = mig.balance_check(legacy)
    check(bal["checked"] == 24 and bal["ok"] is True and bal["mismatches"] == [] and bal["closing"] == legacy["meta"]["closing_balances"], "seeded balance check")
    check(list(bal["closing"]) == sorted(bal["closing"]), "closing sorted")
    small = {"meta": {"opening_balances": {"A": 100, "B": 0}, "closing_balances": {"A": -60, "B": 170, "X": -10}},
             "txs": [{"tx_id": "T1", "seq": 1, "amount_cents": 150, "debit_account": "A", "credit_account": "B"},
                     {"tx_id": "T2", "seq": 2, "amount_cents": 10, "debit_account": "X", "credit_account": "B"},
                     {"tx_id": "T3", "seq": 3, "amount_cents": 0, "debit_account": "ZZ", "credit_account": "YY"}]}
    bad = mig.balance_check(small)
    kinds = [m["kind"] for m in bad["mismatches"]]
    check(bad["checked"] == 2 and bad["ok"] is False, "balance check counts only posting txs")
    check(kinds.count("NEGATIVE_BALANCE") == 2 and kinds.count("UNKNOWN_ACCOUNT") == 1 and "CLOSING_MISMATCH" in kinds, "balance check mismatch kinds")
    unknown_tx = [m for m in bad["mismatches"] if m["kind"] == "UNKNOWN_ACCOUNT"]
    check(any(m.get("account") == "X" for m in unknown_tx), "unknown account X reported")
    small2 = copy.deepcopy(small)
    small2["meta"]["closing_balances"] = {"A": -50, "B": 160, "X": -10}
    small2["meta"]["closing_balances"].pop("X")
    small2["meta"]["closing_balances"]["X"] = -10
    bad2 = mig.balance_check(small2)
    check([m["kind"] for m in bad2["mismatches"]].count("CLOSING_MISMATCH") == 0, "matching closing has no CLOSING_MISMATCH")
    small2["meta"]["closing_balances"]["B"] = 1
    bad3 = mig.balance_check(small2)
    closing = [m for m in bad3["mismatches"] if m["kind"] == "CLOSING_MISMATCH"]
    check(len(closing) == 1 and closing[0]["account"] == "B", "closing mismatch account")
    vouchers = mig.verify_vouchers(legacy)
    check(vouchers == {"checked": 13, "confirmed_total_cents": 9245800, "ok": True, "mismatches": []}, "seeded voucher verification")
    bad_legacy = copy.deepcopy(legacy)
    for e in bad_legacy["entries"]:
        if e["state_type"] == "voucher":
            e["payload"]["signature"] = "0" * 64
    vbad = mig.verify_vouchers(bad_legacy)
    check(vbad["ok"] is False and [m["kind"] for m in vbad["mismatches"]].count("BAD_SIGNATURE") == 13, "bad signatures detected")
    bad_legacy = copy.deepcopy(legacy)
    bad_legacy["meta"]["voucher_confirmed_total_cents"] += 1
    vbad = mig.verify_vouchers(bad_legacy)
    check(vbad["ok"] is False and [m["kind"] for m in vbad["mismatches"]] == ["TOTAL_MISMATCH"], "voucher total mismatch detected")
    dual = mig.dual_run(legacy)
    check(dual == {"matched": 55, "mismatches": [], "ok": True}, "seeded dual run")
    ledger_bad = mig.build_ledger(legacy)
    posting_index = next(i for i, f in enumerate(ledger_bad["flows"]) if f["amount_cents"] > 0)
    ledger_bad["flows"][posting_index]["amount_cents"] += 1
    dual_bad = mig.dual_run(legacy, ledger=ledger_bad)
    check(dual_bad["ok"] is False and dual_bad["mismatches"], "dual run detects result mismatch")
    check(dual_bad["mismatches"][0]["kind"] == "RESULT_MISMATCH" and "amount_cents" in dual_bad["mismatches"][0]["fields"], "result mismatch fields")
    check(dual_bad["mismatches"][0]["seq"] == ledger_bad["flows"][posting_index]["seq"], "result mismatch seq")
    extra = copy.deepcopy(legacy)
    extra_tx = copy.deepcopy(extra["txs"][0])
    extra_tx["seq"] = 56
    extra_tx["tx_id"] = "TX-0056"
    extra["txs"].append(extra_tx)
    base_ledger = mig.build_ledger(legacy)
    dual_count = mig.dual_run(extra, ledger=base_ledger)
    check(dual_count["ok"] is False and any(m["kind"] == "COUNT_MISMATCH" for m in dual_count["mismatches"]), "dual run detects count mismatch")
    states = [
        {"state_class": "ReinZState", "legacy_seq": 2, "fields": {"bLong": 2, "aText": "x", "flag": True, "cInt": 0}},
        {"state_class": "ReinZState", "legacy_seq": 5, "fields": {"other": "y"}},
        {"state_class": "AState", "legacy_seq": 1, "fields": {"z": 9}},
    ]
    flows = [{"flow": "FlowTwo"}, {"flow": "FlowOne"}, {"flow": "FlowTwo"}]
    kotlin = mig.render_kotlin(states, flows)
    check(sorted(kotlin) == ["kotlin/flows/FlowOne.kt", "kotlin/flows/FlowTwo.kt", "kotlin/states/AState.kt", "kotlin/states/ReinZState.kt"], "render kotlin paths")
    zsrc = kotlin["kotlin/states/ReinZState.kt"]
    check("data class ReinZState(" in zsrc, "state class header")
    check("    val externalId: String," in zsrc and "    val participants: List<Party>," in zsrc, "state fixed fields")
    check("    val aText: String," in zsrc and "    val bLong: Long," in zsrc and "    val cInt: Long," in zsrc and "    val flag: String," in zsrc, "state field types")
    check("    val other:" not in zsrc, "first state by legacy_seq supplies fields")
    check(zsrc.index("val aText") < zsrc.index("val bLong") < zsrc.index("val cInt") < zsrc.index("val flag"), "state fields sorted")
    check(") : ContractState" in zsrc, "state implements ContractState")
    check("class FlowOne(private val externalId: String) : FlowLogic<Unit>() {" in kotlin["kotlin/flows/FlowOne.kt"], "flow class line")


def test_migrate(legacy, legacy_path):
    original_hash = canonical_hash(legacy)
    before = copy.deepcopy(legacy)
    out = tempfile.mkdtemp(prefix="rein_migrate_")
    try:
        report = mig.migrate(legacy, out_dir=out)
        check(set(report) == {"state_count", "flow_count", "state_classes", "flows", "balance", "dual_run", "vouchers", "legacy_readonly", "legacy_sha256", "kotlin_artifacts", "corda_digest"}, "migrate report keys")
        check(legacy == before, "migrate does not mutate legacy")
        check(report["state_count"] == 55 and report["flow_count"] == 55, "migrate counts")
        check(report["state_classes"] == ["ReinClaimState", "ReinNetState", "ReinRecoveryState", "ReinTreatyState", "ReinVoucherState"], "migrate state classes")
        check(report["flows"] == ["ClaimAssessmentFlow", "ClaimRegistrationFlow", "NetSettlementFlow", "RecoveryBookingFlow", "TreatyAmendmentFlow", "TreatyCreateFlow", "VoucherIssueFlow", "VoucherUpgradeFlow"], "migrate flows")
        check(report["legacy_readonly"] is True and report["legacy_sha256"] == original_hash, "migrate legacy readonly flag/hash")
        check(report["balance"]["ok"] is True and report["dual_run"]["ok"] is True and report["vouchers"]["ok"] is True, "migrate subchecks ok")
        ledger = mig.build_ledger(legacy)
        check(report["corda_digest"] == canonical_hash({"states": ledger["states"], "flows": ledger["flows"]}), "corda digest")
        check(report["kotlin_artifacts"] == sorted(report["kotlin_artifacts"]) and len(report["kotlin_artifacts"]) == 13, "kotlin artifact list")
        for rel in report["kotlin_artifacts"]:
            check(os.path.isfile(os.path.join(out, *rel.split("/"))), "artifact exists " + rel)
        with open(os.path.join(out, "corda_ledger.json"), encoding="utf-8") as handle:
            written_ledger = json.load(handle)
        check(written_ledger == ledger, "corda_ledger.json equals ledger")
        with open(os.path.join(out, "migration_report.json"), encoding="utf-8") as handle:
            written_report = json.load(handle)
        check(written_report == report, "migration_report.json equals report")
        state_src = open(os.path.join(out, "kotlin", "states", "ReinTreatyState.kt"), encoding="utf-8").read()
        check("    val shareBps: Long," in state_src and "    val status: String," in state_src and "    val treatyId: String," in state_src, "generated treaty state source")
        flow_src = open(os.path.join(out, "kotlin", "flows", "TreatyCreateFlow.kt"), encoding="utf-8").read()
        check("class TreatyCreateFlow(private val externalId: String) : FlowLogic<Unit>() {" in flow_src, "generated flow source")
        report2 = mig.migrate(legacy)
        check(report2 == report, "migrate without out_dir same report")
        out2 = tempfile.mkdtemp(prefix="rein_disk_")
        try:
            with open(legacy_path, "rb") as handle:
                file_hash = hashlib.sha256(handle.read()).hexdigest()
            disk_report = mig.migrate_from_disk(legacy_path, out2)
            check(disk_report["legacy_file_sha256"] == file_hash and disk_report["legacy_file_unchanged"] is True, "migrate_from_disk hashes")
            check(set(disk_report) == set(report) | {"legacy_file_sha256", "legacy_file_unchanged"}, "migrate_from_disk extra keys")
            with open(os.path.join(out2, "migration_report.json"), encoding="utf-8") as handle:
                written = json.load(handle)
            check("legacy_file_sha256" not in written and "legacy_file_unchanged" not in written, "migration_report.json written before file fields")
            with open(legacy_path, "rb") as handle:
                check(hashlib.sha256(handle.read()).hexdigest() == file_hash, "legacy file bytes unchanged")
            check(os.path.isfile(os.path.join(out2, "corda_ledger.json")), "disk run wrote ledger")
        finally:
            shutil.rmtree(out2, ignore_errors=True)
    finally:
        shutil.rmtree(out, ignore_errors=True)


def test_seed_integration(seed):
    registry = seed["orgs"]
    check(admit(registry, "CED-01", "claim:register", "T-0001", 55) is True, "seed admission cedent claim register")
    check(admit(registry, "RE-01", "net:settle", "T-0001", 55) is True, "seed admission reinsurer net settle")
    check(admit(registry, "BRK-01", "treaty:amend", "T-0002", 55) is True, "seed admission broker treaty amend")
    check(admit(registry, "ARB-01", "dispute:award", "T-0001", 55) is True, "seed admission arbiter award")
    expect_code("ORG_INACTIVE", admit, registry, "CED-03", "claim:register", "T-0004", 1)
    expect_code("ORG_INACTIVE", admit, registry, "RE-02", "net:settle", "T-0004", 1)
    expect_code("ORG_TREATY_DENIED", admit, registry, "CED-01", "claim:register", "T-0003", 1)
    expect_code("ORG_CERT_EXPIRED", admit, registry, "BRK-01", "treaty:create", "T-0001", 901)
    check(admit(registry, "BRK-01", "treaty:create", "T-0001", 900) is True, "seed broker expiry equality valid")
    book = TreatyBook()
    for item in sorted(seed["treaties"], key=lambda t: (t["treaty_id"], t["version"])):
        check(book.freeze(item["treaty_id"], item["version"], item["clause"]) == item["version"], "seed freeze %s v%s" % (item["treaty_id"], item["version"]))
    check(len({t["treaty_id"] for t in seed["treaties"]}) == 4, "seed treaty count")
    for tid in sorted({t["treaty_id"] for t in seed["treaties"]}):
        expected_versions = sorted(t["version"] for t in seed["treaties"] if t["treaty_id"] == tid)
        check(book.versions(tid) == expected_versions, "seed treaty versions " + tid)
        lin = book.lineage(tid)
        check(all(lin[i]["parent_hash"] == lin[i - 1]["record_hash"] for i in range(1, len(lin))), "seed treaty lineage " + tid)
    claims = ClaimBook()
    for item in seed["claims"]:
        rec = claims.register(item)
        check(rec["state"] == "REGISTERED", "seed claim register " + item["claim_id"])
    check(claims.count() == 10, "seed claim count")
    for item in seed["claims"]:
        claims.transition(item["claim_id"], "ASSESSING")
        claims.transition(item["claim_id"], "APPROVED")
        claims.transition(item["claim_id"], "SETTLED")
        check(claims.get(item["claim_id"])["state"] == "SETTLED", "seed claim settled " + item["claim_id"])
        check(claims.by_report_no(item["report_no"]) == item["claim_id"], "seed claim report lookup " + item["claim_id"])
    for item in seed["claims"]:
        acc = accrue_reserve(item["loss_cents"], [], item["age_days"])
        check(acc["bps"] == aging_bps(item["age_days"]) and acc["reserve_cents"] == item["loss_cents"] * acc["bps"] // 10000, "seed reserve accrue " + item["claim_id"])
    for item in seed["nets"]:
        fee = fee_amount(item["recovery_cents"], item["fee_bps"])
        check(fee == item["fee_cents"], "seed net fee " + item["net_id"])
        net = net_recovery(item["recovery_cents"], item["arrears_cents"], item["deposit_cents"], item["fee_bps"])
        check(net["fee_cents"] == item["fee_cents"] and net["net_cents"] == item["net_cents"] and net["direction"] == item["direction"], "seed net result " + item["net_id"])
    disc = seed["dispute"]
    dbook = DisputeBook()
    entry = dbook.open(disc["dispute_id"], disc["recovery_id"], disc["reason"], disc["original_amount_cents"])
    check(dbook.is_frozen(disc["recovery_id"]) is True, "seed dispute frozen")
    expect_code("RECOVERY_FROZEN", dbook.attempt_settle, disc["recovery_id"], disc["original_amount_cents"])
    award_entry = dbook.award(disc["dispute_id"], disc["award_cents"], disc["evidence"])
    check(award_entry["data"]["from_cents"] == disc["original_amount_cents"] and award_entry["data"]["to_cents"] == disc["award_cents"], "seed dispute award amounts")
    check(dbook.attempt_settle(disc["recovery_id"], disc["award_cents"]) is True and dbook.verify_chain() is True, "seed dispute settled and chain valid")
    recon = reconcile(seed["recon"]["policy_lines"], seed["recon"]["ledger_lines"], seed["recon"]["bank_lines"])
    check(recon["matched"] == 7 and recon["parked_cents"] == 241000, "seed recon matched and parked")
    check([d["kind"] for d in recon["differences"]] == ["BANK_DIFF", "BANK_DIFF", "MISSING_BANK"], "seed recon kinds")


def main():
    legacy_path = os.path.join(APP, "legacy", "chain_kv.json")
    with open(os.path.join(APP, "seed", "seed.json"), encoding="utf-8") as handle:
        seed = json.load(handle)
    with open(legacy_path, encoding="utf-8") as handle:
        legacy = json.load(handle)
    test_common()
    test_orgs()
    test_treaty()
    test_share()
    test_claims()
    test_reserve()
    test_net()
    test_recon()
    test_dispute()
    test_batch()
    test_migration_units(legacy)
    test_migrate(legacy, legacy_path)
    test_seed_integration(seed)
    print("SMOKE OK: %d checks passed" % len(CHECKS))


if __name__ == "__main__":
    main()

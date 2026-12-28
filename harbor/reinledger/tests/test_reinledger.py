"""Grading suites for the ReinLedger migration task (10 suites, stdlib unittest)."""
import copy
import hashlib
import json
import os
import sys
import tempfile
import unittest

APP = os.environ.get("REIN_APP", "/app")
if APP not in sys.path:
    sys.path.insert(0, APP)

from reinledger import ReinError  # noqa: E402
from reinledger.orgs import admit  # noqa: E402
from reinledger.treaty import TreatyBook  # noqa: E402
from reinledger.share import premium_share, claim_recovery  # noqa: E402
from reinledger.claims import ClaimBook  # noqa: E402
from reinledger.reserve import aging_bps, accrue_reserve, reverse_reserve  # noqa: E402
from reinledger.net import fee_amount, net_recovery  # noqa: E402
from reinledger.recon import reconcile  # noqa: E402
from reinledger.dispute import DisputeBook  # noqa: E402
from reinledger.batch import SettlementEngine  # noqa: E402
from reinledger import migration as mig  # noqa: E402


def load_seed():
    with open(os.path.join(APP, "seed", "seed.json"), encoding="utf-8") as handle:
        return json.load(handle)


def load_legacy():
    with open(os.path.join(APP, "legacy", "chain_kv.json"), encoding="utf-8") as handle:
        return json.load(handle)


CLAUSE = {"share_bps": 4000, "limit_cents": 9000000, "attachment_cents": 100000, "stop_loss_cents": 25000000}


class Base(unittest.TestCase):
    def assertCode(self, code, fn, *args, **kwargs):
        with self.assertRaises(ReinError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)


class Suite01Org(Base):
    def setUp(self):
        self.reg = load_seed()["orgs"]

    def test_admits_valid_requests(self):
        self.assertTrue(admit(self.reg, "CED-01", "claim:register", "T-0001", 100))
        self.assertTrue(admit(self.reg, "RE-01", "net:settle", "T-0004", 9999))
        self.assertTrue(admit(self.reg, "BRK-01", "treaty:amend", "T-0002", 900))
        self.assertTrue(admit(self.reg, "ARB-01", "dispute:award", "T-0003", 1))

    def test_rejects_unknown_org(self):
        self.assertCode("ORG_UNKNOWN", admit, self.reg, "GHOST-99", "claim:register", "T-0001", 1)

    def test_rejects_suspended_and_revoked_orgs(self):
        self.assertCode("ORG_INACTIVE", admit, self.reg, "RE-02", "net:settle", "T-0004", 10)
        self.assertCode("ORG_INACTIVE", admit, self.reg, "CED-03", "claim:register", "T-0004", 10)

    def test_rejects_role_mismatch(self):
        self.assertCode("ORG_ROLE_DENIED", admit, self.reg, "RE-01", "treaty:create", "T-0001", 10)
        self.assertCode("ORG_ROLE_DENIED", admit, self.reg, "CED-01", "net:settle", "T-0001", 10)
        self.assertCode("ORG_ROLE_DENIED", admit, self.reg, "BRK-01", "claim:register", "T-0001", 10)

    def test_rejects_treaty_partition_violation(self):
        self.assertCode("ORG_TREATY_DENIED", admit, self.reg, "CED-02", "claim:register", "T-0001", 10)
        self.assertCode("ORG_TREATY_DENIED", admit, self.reg, "CED-01", "claim:register", "T-0003", 10)

    def test_certificate_expiry_boundary(self):
        self.assertTrue(admit(self.reg, "CED-02", "claim:register", "T-0003", 600))
        self.assertCode("ORG_CERT_EXPIRED", admit, self.reg, "CED-02", "claim:register", "T-0003", 601)
        self.assertTrue(admit(self.reg, "BRK-01", "treaty:create", "T-0004", 900))
        self.assertCode("ORG_CERT_EXPIRED", admit, self.reg, "BRK-01", "treaty:create", "T-0004", 901)


class Suite02Treaty(Base):
    def setUp(self):
        self.book = TreatyBook()
        self.c1 = {"share_bps": 4000, "limit_cents": 5000000, "attachment_cents": 100000, "stop_loss_cents": 25000000}
        self.book.freeze("T-0001", 1, self.c1)

    def test_versions_are_append_only(self):
        self.assertEqual(self.book.amend("T-0001", {"limit_cents": 6000000}), 2)
        self.assertEqual(self.book.get("T-0001", 1)["clause"]["limit_cents"], 5000000)
        self.assertEqual(self.book.get("T-0001", 2)["clause"]["limit_cents"], 6000000)
        self.assertEqual(self.book.versions("T-0001"), [1, 2])
        self.assertEqual(self.c1["limit_cents"], 5000000)

    def test_duplicate_version_and_gap_rejected(self):
        self.assertCode("TREATY_VERSION_EXISTS", self.book.freeze, "T-0001", 1, self.c1)
        self.assertCode("TREATY_VERSION_GAP", self.book.freeze, "T-0001", 3, self.c1)
        self.assertCode("TREATY_VERSION_GAP", self.book.freeze, "T-0002", 2, self.c1)

    def test_amend_rejects_unknown_field_and_treaty(self):
        self.assertCode("TREATY_BAD_FIELD", self.book.amend, "T-0001", {"bonus_bps": 5})
        self.assertEqual(self.book.versions("T-0001"), [1])
        self.assertCode("TREATY_UNKNOWN", self.book.amend, "T-0009", {"limit_cents": 1})
        self.assertCode("TREATY_UNKNOWN", self.book.get, "T-0009", 1)

    def test_clause_validation(self):
        self.assertCode("TREATY_BAD_CLAUSE", self.book.freeze, "T-0003", 1, {"share_bps": 100})
        bad = dict(self.c1); bad["limit_cents"] = -1
        self.assertCode("AMOUNT_INVALID", self.book.freeze, "T-0003", 1, bad)
        bad = dict(self.c1); bad["share_bps"] = 10001
        self.assertCode("SHARE_BPS_INVALID", self.book.freeze, "T-0003", 1, bad)

    def test_returned_records_are_copies_and_lineage_chains(self):
        self.book.amend("T-0001", {"attachment_cents": 150000})
        self.book.amend("T-0001", {"stop_loss_cents": 26000000})
        lineage = self.book.lineage("T-0001")
        self.assertEqual(lineage[0]["parent_hash"], "GENESIS")
        self.assertEqual(lineage[1]["parent_hash"], lineage[0]["record_hash"])
        self.assertEqual(lineage[2]["parent_hash"], lineage[1]["record_hash"])
        got = self.book.get("T-0001", 1)
        got["clause"]["limit_cents"] = 1
        self.assertEqual(self.book.get("T-0001", 1)["clause"]["limit_cents"], 5000000)


class Suite03Share(Base):
    def test_premium_half_up_rounding(self):
        self.assertEqual(premium_share(10001, 5000), 5001)
        self.assertEqual(premium_share(1, 5000), 1)
        self.assertEqual(premium_share(100, 10000), 100)
        self.assertEqual(premium_share(100, 0), 0)
        self.assertEqual(premium_share(9999, 2500), 2500)

    def test_share_bps_validation(self):
        self.assertCode("SHARE_BPS_INVALID", premium_share, 100, 10001)
        self.assertCode("SHARE_BPS_INVALID", premium_share, 100, -1)
        self.assertCode("SHARE_BPS_INVALID", premium_share, 100, True)
        self.assertCode("AMOUNT_INVALID", premium_share, -1, 100)

    def test_claim_attachment_threshold(self):
        clause = {"share_bps": 4000, "limit_cents": 9000000, "attachment_cents": 100000, "stop_loss_cents": 25000000}
        self.assertEqual(claim_recovery(100000, clause), 0)
        self.assertEqual(claim_recovery(150000, clause), 20000)
        self.assertEqual(claim_recovery(250000, clause), 60000)

    def test_claim_recovery_floors_cents(self):
        clause = {"share_bps": 3333, "limit_cents": 9000000, "attachment_cents": 0, "stop_loss_cents": 25000000}
        self.assertEqual(claim_recovery(100001, clause), 33330)
        self.assertEqual(claim_recovery(3, clause), 0)

    def test_claim_recovery_limit_cap(self):
        clause = {"share_bps": 4000, "limit_cents": 1000000, "attachment_cents": 100000, "stop_loss_cents": 25000000}
        self.assertEqual(claim_recovery(10000000, clause), 1000000)

    def test_claim_recovery_stop_loss_aggregate_cap(self):
        clause = {"share_bps": 4000, "limit_cents": 9000000, "attachment_cents": 0, "stop_loss_cents": 5000000}
        self.assertEqual(claim_recovery(2100000, clause, 4600000), 400000)
        self.assertEqual(claim_recovery(2100000, clause, 5000000), 0)
        self.assertEqual(claim_recovery(2100000, clause, 5500000), 0)
        self.assertCode("AMOUNT_INVALID", claim_recovery, 2100000, clause, -1)
        self.assertCode("AMOUNT_INVALID", claim_recovery, -5, clause)


class Suite04Claims(Base):
    def test_register_and_unique_report_no(self):
        book = ClaimBook()
        rec = book.register({"claim_id": "CLM-1", "report_no": "RPT-1", "treaty_id": "T-0001", "loss_cents": 500})
        self.assertEqual(rec["state"], "REGISTERED")
        self.assertCode("CLAIM_DUPLICATE_REPORT_NO", book.register,
                        {"claim_id": "CLM-2", "report_no": "RPT-1", "treaty_id": "T-0001", "loss_cents": 500})
        self.assertCode("CLAIM_DUPLICATE_ID", book.register,
                        {"claim_id": "CLM-1", "report_no": "RPT-2", "treaty_id": "T-0001", "loss_cents": 500})
        self.assertEqual(book.by_report_no("RPT-1"), "CLM-1")
        self.assertEqual(book.count(), 1)

    def test_register_validation(self):
        book = ClaimBook()
        self.assertCode("CLAIM_BAD_RECORD", book.register, {"claim_id": "C1", "report_no": "R1"})
        self.assertCode("AMOUNT_INVALID", book.register,
                        {"claim_id": "C1", "report_no": "R1", "treaty_id": "T-0001", "loss_cents": -3})
        self.assertCode("CLAIM_UNKNOWN", book.get, "NOPE")
        self.assertCode("CLAIM_UNKNOWN", book.by_report_no, "NOPE")

    def test_forward_transitions_only(self):
        book = ClaimBook()
        book.register({"claim_id": "C1", "report_no": "R1", "treaty_id": "T-0001", "loss_cents": 10})
        self.assertEqual(book.transition("C1", "ASSESSING")["state"], "ASSESSING")
        self.assertCode("CLAIM_BAD_TRANSITION", book.transition, "C1", "REGISTERED")
        self.assertEqual(book.transition("C1", "APPROVED")["state"], "APPROVED")
        self.assertEqual(book.transition("C1", "SETTLED")["state"], "SETTLED")
        self.assertCode("CLAIM_BAD_TRANSITION", book.transition, "C1", "SETTLED")

    def test_skip_transition_rejected(self):
        book = ClaimBook()
        book.register({"claim_id": "C1", "report_no": "R1", "treaty_id": "T-0001", "loss_cents": 10})
        self.assertCode("CLAIM_BAD_TRANSITION", book.transition, "C1", "APPROVED")
        self.assertCode("CLAIM_BAD_TRANSITION", book.transition, "C1", "SETTLED")
        self.assertCode("CLAIM_UNKNOWN_STATE", book.transition, "C1", "CLOSED")
        self.assertCode("CLAIM_UNKNOWN", book.transition, "NOPE", "ASSESSING")

    def test_returned_records_are_copies(self):
        book = ClaimBook()
        rec = book.register({"claim_id": "C1", "report_no": "R1", "treaty_id": "T-0001", "loss_cents": 10})
        rec["loss_cents"] = 99
        self.assertEqual(book.get("C1")["loss_cents"], 10)

    def test_seed_claims_register(self):
        book = ClaimBook()
        for claim in load_seed()["claims"]:
            book.register(dict(claim))
        self.assertEqual(book.count(), 10)


class Suite05Reserve(Base):
    def test_aging_boundaries(self):
        self.assertEqual(aging_bps(0), 10000)
        self.assertEqual(aging_bps(30), 10000)
        self.assertEqual(aging_bps(31), 8000)
        self.assertEqual(aging_bps(90), 8000)
        self.assertEqual(aging_bps(91), 6000)
        self.assertEqual(aging_bps(180), 6000)
        self.assertEqual(aging_bps(181), 4000)
        self.assertCode("RESERVE_BAD_AGE", aging_bps, -1)

    def test_accrual_counts_only_on_chain_vouchers(self):
        result = accrue_reserve(1000000, [
            {"voucher_id": "V-2", "amount_cents": 200000, "on_chain": True},
            {"voucher_id": "V-1", "amount_cents": 100000, "on_chain": False}], 31)
        self.assertEqual(result["outstanding_cents"], 800000)
        self.assertEqual(result["bps"], 8000)
        self.assertEqual(result["reserve_cents"], 640000)
        self.assertEqual(result["applied_vouchers"], ["V-2"])

    def test_accrual_floors_and_clamps(self):
        self.assertEqual(accrue_reserve(1001, [], 31)["reserve_cents"], 800)
        self.assertEqual(accrue_reserve(1001, [], 181)["reserve_cents"], 400)
        zero = accrue_reserve(500, [{"voucher_id": "V", "amount_cents": 900, "on_chain": True}], 10)
        self.assertEqual(zero["outstanding_cents"], 0)
        self.assertEqual(zero["reserve_cents"], 0)
        self.assertCode("AMOUNT_INVALID", accrue_reserve, -1, [], 10)

    def test_reversal_is_bounded_and_traceable(self):
        accrual = {"reserve_cents": 640000}
        first = reverse_reserve(accrual, 100000, "partial release")
        self.assertEqual(first["remaining_cents"], 540000)
        self.assertEqual(accrual, {"reserve_cents": 640000})
        second = reverse_reserve(first, 440000, "second release")
        self.assertEqual(second["remaining_cents"], 100000)
        self.assertEqual([h["seq"] for h in second["history"]], [1, 2])
        self.assertEqual([h["reason"] for h in second["history"]], ["partial release", "second release"])
        self.assertCode("RESERVE_OVER_REVERSE", reverse_reserve, second, 100001, "too much")
        final = reverse_reserve(second, 100000, "final release")
        self.assertEqual(final["remaining_cents"], 0)
        self.assertCode("RESERVE_BAD_AMOUNT", reverse_reserve, accrual, 0, "none")
        self.assertCode("RESERVE_BAD_AMOUNT", reverse_reserve, accrual, -1, "neg")
        self.assertCode("RESERVE_BAD_REASON", reverse_reserve, accrual, 1, "  ")


class Suite06Net(Base):
    def test_fee_floors(self):
        self.assertEqual(fee_amount(10001, 25), 25)
        self.assertEqual(fee_amount(399, 25), 0)
        self.assertCode("NET_FEE_INVALID", fee_amount, 100, 10001)
        self.assertCode("NET_FEE_INVALID", fee_amount, 100, -1)

    def test_receivable_net(self):
        result = net_recovery(4557650, 120000, 250000, 25)
        self.assertEqual(result, {"fee_cents": 11394, "net_cents": 4176256,
                                  "abs_cents": 4176256, "direction": "RECEIVABLE"})

    def test_fee_floor_in_net(self):
        result = net_recovery(10001, 0, 0, 25)
        self.assertEqual(result["fee_cents"], 25)
        self.assertEqual(result["net_cents"], 9976)

    def test_payable_and_nil(self):
        payable = net_recovery(100000, 60000, 50000, 0)
        self.assertEqual(payable["net_cents"], -10000)
        self.assertEqual(payable["abs_cents"], 10000)
        self.assertEqual(payable["direction"], "PAYABLE")
        nil = net_recovery(100000, 60000, 40000, 0)
        self.assertEqual(nil["net_cents"], 0)
        self.assertEqual(nil["direction"], "NIL")

    def test_deposit_is_subtracted(self):
        result = net_recovery(1000000, 0, 300000, 0)
        self.assertEqual(result["net_cents"], 700000)
        self.assertEqual(result["direction"], "RECEIVABLE")

    def test_amount_validation(self):
        self.assertCode("AMOUNT_INVALID", net_recovery, -1, 0, 0)
        self.assertCode("AMOUNT_INVALID", net_recovery, 10, -1, 0)
        self.assertCode("AMOUNT_INVALID", net_recovery, 10, 0, -1)
        self.assertCode("NET_FEE_INVALID", net_recovery, 10, 0, 0, 0.5)
        self.assertCode("NET_FEE_INVALID", net_recovery, 10, 0, 0, True)
        self.assertCode("AMOUNT_INVALID", net_recovery, 10.5, 0, 0)


class Suite07Recon(Base):
    def test_seed_reconciliation(self):
        recon = load_seed()["recon"]
        result = reconcile(recon["policy_lines"], recon["ledger_lines"], recon["bank_lines"])
        self.assertEqual(result["matched"], 7)
        by_key = {d["key"]: d for d in result["differences"]}
        self.assertEqual(sorted(by_key), ["PAY-0002", "PAY-0007", "PAY-0008"])
        self.assertEqual(by_key["PAY-0002"]["kind"], "BANK_DIFF")
        self.assertEqual(by_key["PAY-0002"]["parked_cents"], 1000)
        self.assertEqual(by_key["PAY-0007"]["kind"], "BANK_DIFF")
        self.assertEqual(by_key["PAY-0007"]["parked_cents"], 20000)
        self.assertEqual(by_key["PAY-0008"]["kind"], "MISSING_BANK")
        self.assertEqual(by_key["PAY-0008"]["parked_cents"], 220000)
        self.assertEqual(result["parked_cents"], 241000)

    def test_difference_kinds(self):
        self.assertEqual(reconcile([{"key": "K", "amount_cents": 500}], [{"key": "K", "amount_cents": 400}],
                                   [{"key": "K", "amount_cents": 500}])["differences"][0]["kind"], "LEDGER_DIFF")
        self.assertEqual(reconcile([{"key": "K", "amount_cents": 400}], [{"key": "K", "amount_cents": 500}],
                                   [{"key": "K", "amount_cents": 500}])["differences"][0]["kind"], "POLICY_DIFF")
        self.assertEqual(reconcile([{"key": "K", "amount_cents": 100}], [{"key": "K", "amount_cents": 200}],
                                   [{"key": "K", "amount_cents": 300}])["differences"][0]["kind"], "TRIPLE_DIFF")
        self.assertEqual(reconcile([{"key": "K", "amount_cents": 100}], [{"key": "K", "amount_cents": 100}],
                                   [])["differences"][0]["kind"], "MISSING_BANK")
        self.assertEqual(reconcile([{"key": "K", "amount_cents": 100}], [],
                                   [{"key": "K", "amount_cents": 100}])["differences"][0]["kind"], "MISSING_LEDGER")
        self.assertEqual(reconcile([], [{"key": "K", "amount_cents": 100}],
                                   [{"key": "K", "amount_cents": 100}])["differences"][0]["kind"], "MISSING_POLICY")
        only_policy = reconcile([{"key": "K", "amount_cents": 100}], [], [])
        self.assertEqual(only_policy["differences"][0]["kind"], "INCOMPLETE")
        self.assertEqual(only_policy["parked_cents"], 100)

    def test_parked_sign_and_abs(self):
        result = reconcile([{"key": "K", "amount_cents": 400}], [{"key": "K", "amount_cents": 500}],
                           [{"key": "K", "amount_cents": 500}])
        self.assertEqual(result["differences"][0]["parked_cents"], -100)
        self.assertEqual(result["parked_cents"], 100)

    def test_duplicate_keys_rejected(self):
        self.assertCode("RECON_DUPLICATE_KEY", reconcile,
                        [{"key": "K", "amount_cents": 1}, {"key": "K", "amount_cents": 2}], [], [])
        self.assertCode("RECON_DUPLICATE_KEY", reconcile, [], [],
                        [{"key": "K", "amount_cents": 1}, {"key": "K", "amount_cents": 2}])
        self.assertCode("RECON_DUPLICATE_KEY", reconcile, [],
                        [{"key": "K", "amount_cents": 1}, {"key": "K", "amount_cents": 1}], [])
        self.assertCode("AMOUNT_INVALID", reconcile, [{"key": "K", "amount_cents": "1"}], [], [])

    def test_all_matched(self):
        lines = [{"key": "A", "amount_cents": 1}, {"key": "B", "amount_cents": 2}]
        result = reconcile(lines, copy.deepcopy(lines), copy.deepcopy(lines))
        self.assertEqual(result, {"matched": 2, "differences": [], "parked_cents": 0})
        self.assertEqual(reconcile([], [], []), {"matched": 0, "differences": [], "parked_cents": 0})


class Suite08Dispute(Base):
    def test_freeze_blocks_settlement(self):
        book = DisputeBook()
        book.open("DSP-1", "REC-0001", "quota review", 1000000)
        self.assertTrue(book.is_frozen("REC-0001"))
        self.assertCode("RECOVERY_FROZEN", book.attempt_settle, "REC-0001", 1000000)
        self.assertEqual(book.status("DSP-1")["status"], "OPEN")
        self.assertEqual(len(book.entries()), 1)
        self.assertTrue(book.verify_chain())

    def test_open_guards(self):
        book = DisputeBook()
        book.open("DSP-1", "REC-0001", "quota review", 1000000)
        self.assertCode("DISPUTE_EXISTS", book.open, "DSP-1", "REC-0002", "again", 5)
        self.assertCode("RECOVERY_ALREADY_FROZEN", book.open, "DSP-2", "REC-0001", "again", 5)
        self.assertCode("DISPUTE_BAD_REASON", book.open, "DSP-3", "REC-0003", "", 5)
        self.assertCode("AMOUNT_INVALID", book.open, "DSP-4", "REC-0004", "x", -1)

    def test_award_amends_and_unfreezes(self):
        book = DisputeBook()
        book.open("DSP-1", "REC-0001", "quota review", 1000000)
        evidence = {"panel": "ARB-01", "case": "ARB-2026-0001"}
        entry = book.award("DSP-1", 990000, evidence)
        self.assertEqual(entry["kind"], "AWARD")
        self.assertEqual(entry["data"]["from_cents"], 1000000)
        self.assertEqual(entry["data"]["to_cents"], 990000)
        self.assertFalse(book.is_frozen("REC-0001"))
        self.assertTrue(book.attempt_settle("REC-0001", 990000))
        self.assertCode("SETTLEMENT_MISMATCH", book.attempt_settle, "REC-0001", 1000000)
        self.assertEqual(book.status("DSP-1")["status"], "AWARDED")
        self.assertEqual(len(book.entries()), 2)
        self.assertTrue(book.verify_chain())

    def test_award_guards(self):
        book = DisputeBook()
        book.open("DSP-1", "REC-0001", "quota review", 1000000)
        book.award("DSP-1", 990000, {"panel": "ARB-01"})
        self.assertCode("DISPUTE_CLOSED", book.award, "DSP-1", 980000, {"panel": "ARB-01"})
        self.assertCode("DISPUTE_UNKNOWN", book.award, "DSP-9", 1, {"panel": "ARB-01"})
        second = DisputeBook()
        second.open("DSP-1", "REC-0001", "q", 10)
        self.assertCode("DISPUTE_BAD_EVIDENCE", second.award, "DSP-1", 5, {})
        self.assertCode("AMOUNT_INVALID", second.award, "DSP-1", -1, {"panel": "ARB-01"})
        self.assertCode("AMOUNT_INVALID", second.attempt_settle, "REC-0009", -1)

    def test_chain_tamper_detected_and_entries_are_copies(self):
        book = DisputeBook()
        book.open("DSP-1", "REC-0001", "quota review", 1000000)
        book.award("DSP-1", 990000, {"panel": "ARB-01"})
        entries = book.entries()
        self.assertTrue(book.verify_chain(entries))
        entries[0]["data"]["original_amount_cents"] = 1
        self.assertFalse(book.verify_chain(entries))
        self.assertTrue(book.verify_chain(book.entries()))
        entries = book.entries()
        entries[0]["entry_hash"] = "0" * 64
        self.assertFalse(book.verify_chain(entries))
        entries = book.entries()
        entries[1]["prev_hash"] = "GENESIS"
        self.assertFalse(book.verify_chain(entries))

    def test_seed_dispute_scenario(self):
        seed = load_seed()
        datum = seed["dispute"]
        book = DisputeBook()
        book.open(datum["dispute_id"], datum["recovery_id"], datum["reason"], datum["original_amount_cents"])
        self.assertCode("RECOVERY_FROZEN", book.attempt_settle, datum["recovery_id"], datum["original_amount_cents"])
        book.award(datum["dispute_id"], datum["award_cents"], datum["evidence"])
        self.assertTrue(book.attempt_settle(datum["recovery_id"], datum["award_cents"]))
        self.assertTrue(book.verify_chain())


class Suite09Batch(Base):
    def engine(self, depth=6):
        return SettlementEngine(confirmation_depth=depth)

    def test_settle_and_replay_idempotent(self):
        eng = self.engine()
        e1 = [{"account": "A", "amount_cents": 1000}, {"account": "B", "amount_cents": -400}]
        r1 = eng.settle("B1", 1, e1)
        self.assertEqual((r1["height"], r1["replayed"]), (1, False))
        self.assertEqual(r1["balances"], {"A": 1000, "B": -400})
        r2 = eng.settle("B2", 2, [{"account": "A", "amount_cents": 500}])
        self.assertEqual((r2["height"], r2["replayed"]), (2, False))
        self.assertEqual(r2["balances"], {"A": 1500, "B": -400})
        again = eng.settle("B1", 1, e1)
        self.assertEqual(again["replayed"], True)
        self.assertEqual(again["height"], 1)
        self.assertEqual(again["balances"], {"A": 1500, "B": -400})
        self.assertEqual(len(eng.block_hashes()), 2)
        self.assertEqual(eng.confirmations(1), 2)
        self.assertEqual(eng.confirmations(2), 1)
        self.assertEqual(eng.confirmations(0), 0)
        self.assertEqual(eng.confirmations(3), 0)

    def test_batch_conflict(self):
        eng = self.engine()
        eng.settle("B1", 1, [{"account": "A", "amount_cents": 1000}])
        self.assertCode("BATCH_CONFLICT", eng.settle, "B1", 1, [{"account": "A", "amount_cents": 999}])
        self.assertEqual(eng.balances(), {"A": 1000})

    def test_sequence_gap_and_stale(self):
        eng = self.engine()
        eng.settle("B1", 1, [{"account": "A", "amount_cents": 1}])
        self.assertCode("SEQ_GAP", eng.settle, "B3", 3, [{"account": "A", "amount_cents": 1}])
        self.assertCode("SEQ_STALE", eng.settle, "BX", 1, [{"account": "A", "amount_cents": 1}])
        self.assertEqual(len(eng.block_hashes()), 1)
        eng.settle("B2", 2, [{"account": "A", "amount_cents": 1}])
        self.assertEqual(len(eng.block_hashes()), 2)

    def test_rollback_within_depth_replaces_branch(self):
        eng = self.engine(6)
        for seq in range(1, 9):
            eng.settle("B%d" % seq, seq, [{"account": "A", "amount_cents": seq}])
        before = eng.block_hashes()
        result = eng.rollback_to(2)
        self.assertEqual(result["rolled_back"], ["B3", "B4", "B5", "B6", "B7", "B8"])
        self.assertEqual(result["tip_height"], 2)
        self.assertEqual(result["balances"], {"A": 3})
        self.assertEqual(len(eng.block_hashes()), 2)
        self.assertEqual(eng.block_hashes(), before[:2])
        replacement = eng.settle("B3", 3, [{"account": "A", "amount_cents": 300}])
        self.assertEqual((replacement["replayed"], replacement["height"]), (False, 3))
        self.assertEqual(replacement["balances"], {"A": 303})

    def test_rollback_clears_applied_for_resubmission(self):
        eng = self.engine(6)
        for seq in range(1, 4):
            eng.settle("B%d" % seq, seq, [{"account": "A", "amount_cents": seq}])
        eng.rollback_to(2)
        replacement = eng.settle("B3", 3, [{"account": "A", "amount_cents": 77}])
        self.assertEqual(replacement["replayed"], False)
        self.assertEqual(replacement["balances"], {"A": 80})
        self.assertEqual(replacement["height"], 3)

    def test_rollback_too_deep_rejected_and_state_kept(self):
        eng = self.engine(6)
        for seq in range(1, 9):
            eng.settle("B%d" % seq, seq, [{"account": "A", "amount_cents": 1}])
        self.assertEqual(eng.confirmations(3), 6)
        self.assertEqual(eng.confirmations(2), 7)
        self.assertCode("ROLLBACK_TOO_DEEP", eng.rollback_to, 1)
        self.assertEqual(len(eng.block_hashes()), 8)
        self.assertEqual(eng.balances(), {"A": 8})
        ok = eng.rollback_to(2)
        self.assertEqual(ok["tip_height"], 2)

    def test_rollback_height_and_entry_validation(self):
        eng = self.engine()
        self.assertCode("ROLLBACK_BAD_HEIGHT", eng.rollback_to, 0)
        eng.settle("B1", 1, [{"account": "A", "amount_cents": 1}])
        self.assertCode("ROLLBACK_BAD_HEIGHT", eng.rollback_to, 1)
        self.assertCode("ROLLBACK_BAD_HEIGHT", eng.rollback_to, 5)
        self.assertCode("BATCH_BAD_ID", eng.settle, "", 2, [])
        self.assertCode("BATCH_BAD_ENTRY", eng.settle, "B2", 2, [{"account": "", "amount_cents": 1}])
        self.assertCode("BATCH_BAD_ENTRY", eng.settle, "B2", 2, [{"account": "A", "amount_cents": "1"}])
        self.assertCode("SEQ_INVALID", eng.settle, "B2", "2", [])
        self.assertCode("BATCH_BAD_DEPTH", SettlementEngine, 0)


class Suite10Migration(Base):
    def test_map_state_schema_and_camel_case(self):
        legacy = load_legacy()
        states = [mig.map_state(e) for e in legacy["entries"]]
        self.assertEqual(len(states), 55)
        by_type = {}
        for state in states:
            by_type.setdefault(state["state_type"], state)
        treaty = by_type["treaty"]
        self.assertEqual(treaty["state_class"], "ReinTreatyState")
        self.assertEqual(treaty["external_id"], "%s#%d" % (legacy["entries"][0]["address"], 1))
        self.assertEqual(treaty["participants"], sorted(treaty["participants"]))
        self.assertNotIn("participants", treaty["fields"])
        for key in ("shareBps", "limitCents", "attachmentCents", "stopLossCents", "treatyId", "version", "status"):
            self.assertIn(key, treaty["fields"])
        for key in ("share_bps", "limit_cents", "attachment_cents", "stop_loss_cents"):
            self.assertNotIn(key, treaty["fields"])
        self.assertEqual(by_type["claim"]["state_class"], "ReinClaimState")
        for key in ("claimId", "reportNo", "lossCents", "ageDays", "treatyId"):
            self.assertIn(key, by_type["claim"]["fields"])
        self.assertEqual(by_type["recovery"]["state_class"], "ReinRecoveryState")
        self.assertIn("amountCents", by_type["recovery"]["fields"])
        self.assertEqual(by_type["voucher"]["state_class"], "ReinVoucherState")
        for key in ("voucherId", "claimId", "issuedSeq", "signature", "amountCents"):
            self.assertIn(key, by_type["voucher"]["fields"])
        self.assertEqual(by_type["net"]["state_class"], "ReinNetState")
        for key in ("netId", "netCents", "direction", "recoveryCents", "feeCents"):
            self.assertIn(key, by_type["net"]["fields"])

    def test_map_tx_flows(self):
        legacy = load_legacy()
        flows = [mig.map_tx(t) for t in legacy["txs"]]
        self.assertEqual(len(flows), 55)
        self.assertEqual(sorted(set(f["flow"] for f in flows)), sorted(mig.FLOW_MAP.values()))
        self.assertEqual(mig.FLOW_MAP[("treatyd", "create")], "TreatyCreateFlow")
        self.assertEqual(mig.FLOW_MAP[("claimd", "register")], "ClaimRegistrationFlow")
        self.assertEqual(mig.FLOW_MAP[("netd", "upgrade_voucher")], "VoucherUpgradeFlow")
        self.assertEqual(mig.FLOW_MAP[("netd", "settle_net")], "NetSettlementFlow")
        first = flows[0]
        self.assertEqual(first["state_class"], "ReinTreatyState")
        self.assertEqual(first["external_id"], "%s#1" % legacy["txs"][0]["address"])
        self.assertEqual(first["amount_cents"], 0)
        self.assertIsNone(first["debit_account"])
        posting = [f for f in flows if f["amount_cents"] > 0][0]
        self.assertEqual(posting["flow"], "RecoveryBookingFlow")
        self.assertIsNotNone(posting["debit_account"])
        self.assertCode("MIGRATION_UNKNOWN_FLOW", mig.map_tx,
                        {"tx_id": "TX", "seq": 1, "family": "x", "action": "y", "state_type": "treaty", "address": "a",
                         "amount_cents": 0})
        self.assertCode("MIGRATION_UNKNOWN_STATE", mig.map_tx,
                        {"tx_id": "TX", "seq": 1, "family": "treatyd", "action": "create", "state_type": "weird",
                         "address": "a", "amount_cents": 0})
        self.assertCode("MIGRATION_UNKNOWN_STATE", mig.map_state,
                        {"address": "a", "seq": 1, "state_type": "weird", "payload": {}})

    def test_build_ledger_and_balance_check(self):
        legacy = load_legacy()
        ledger = mig.build_ledger(legacy)
        self.assertEqual((len(ledger["states"]), len(ledger["flows"])), (55, 55))
        self.assertEqual(sorted(set(s["state_class"] for s in ledger["states"])),
                         sorted(mig.STATE_CLASS.values()))
        self.assertEqual(ledger["merkle_root"], legacy["meta"]["merkle_root"])
        balance = mig.balance_check(legacy)
        self.assertTrue(balance["ok"])
        self.assertEqual(balance["checked"], 24)
        self.assertEqual(balance["mismatches"], [])
        self.assertEqual(balance["closing"], legacy["meta"]["closing_balances"])
        bad = copy.deepcopy(legacy)
        first_account = sorted(bad["meta"]["closing_balances"])[0]
        bad["meta"]["closing_balances"][first_account] += 1
        self.assertFalse(mig.balance_check(bad)["ok"])
        self.assertIn("CLOSING_MISMATCH", [m["kind"] for m in mig.balance_check(bad)["mismatches"]])
        low = copy.deepcopy(legacy)
        low["meta"]["opening_balances"]["ACCT-RE-01"] = 0
        self.assertFalse(mig.balance_check(low)["ok"])
        self.assertIn("NEGATIVE_BALANCE", [m["kind"] for m in mig.balance_check(low)["mismatches"]])

    def test_voucher_verification(self):
        legacy = load_legacy()
        result = mig.verify_vouchers(legacy)
        self.assertTrue(result["ok"])
        self.assertEqual(result["checked"], 13)
        self.assertEqual(result["confirmed_total_cents"], legacy["meta"]["voucher_confirmed_total_cents"])
        tampered = copy.deepcopy(legacy)
        for entry in tampered["entries"]:
            if entry["state_type"] == "voucher" and entry["payload"]["status"] == "CONFIRMED":
                entry["payload"]["signature"] = "0" * 64
                break
        bad = mig.verify_vouchers(tampered)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["mismatches"][0]["kind"], "BAD_SIGNATURE")
        total = copy.deepcopy(legacy)
        total["meta"]["voucher_confirmed_total_cents"] += 1
        self.assertIn("TOTAL_MISMATCH", [m["kind"] for m in mig.verify_vouchers(total)["mismatches"]])

    def test_dual_run(self):
        legacy = load_legacy()
        result = mig.dual_run(legacy)
        self.assertTrue(result["ok"])
        self.assertEqual(result["matched"], 55)
        self.assertEqual(result["mismatches"], [])
        ledger = mig.build_ledger(legacy)
        tampered = copy.deepcopy(ledger)
        for flow in tampered["flows"]:
            if flow["amount_cents"] > 0:
                flow["amount_cents"] += 1
                break
        bad = mig.dual_run(legacy, tampered)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["mismatches"][0]["kind"], "RESULT_MISMATCH")
        short = copy.deepcopy(ledger)
        short["flows"] = short["flows"][:-1]
        bad = mig.dual_run(legacy, short)
        self.assertFalse(bad["ok"])
        self.assertIn("COUNT_MISMATCH", [m["kind"] for m in bad["mismatches"]])

    def test_migrate_end_to_end_artifacts(self):
        legacy = load_legacy()
        snapshot = copy.deepcopy(legacy)
        report = mig.migrate(legacy)
        self.assertEqual(legacy, snapshot)
        self.assertTrue(report["legacy_readonly"])
        self.assertTrue(report["balance"]["ok"])
        self.assertTrue(report["dual_run"]["ok"])
        self.assertTrue(report["vouchers"]["ok"])
        self.assertEqual((report["state_count"], report["flow_count"]), (55, 55))
        self.assertEqual(len(report["state_classes"]), 5)
        self.assertEqual(len(report["flows"]), 8)
        self.assertEqual(len(report["kotlin_artifacts"]), 13)
        self.assertEqual(report["corda_digest"], mig.migrate(copy.deepcopy(legacy))["corda_digest"])
        with tempfile.TemporaryDirectory() as out_dir:
            report2 = mig.migrate(legacy, out_dir=out_dir)
            self.assertEqual(report2["corda_digest"], report["corda_digest"])
            for state_class in mig.STATE_CLASS.values():
                path = os.path.join(out_dir, "kotlin", "states", state_class + ".kt")
                self.assertTrue(os.path.isfile(path), path)
            for flow in mig.FLOW_MAP.values():
                path = os.path.join(out_dir, "kotlin", "flows", flow + ".kt")
                self.assertTrue(os.path.isfile(path), path)
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "corda_ledger.json")))
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "migration_report.json")))
            with open(os.path.join(out_dir, "kotlin", "states", "ReinTreatyState.kt"), encoding="utf-8") as h:
                treaty_kt = h.read()
            for needle in ("data class ReinTreatyState(", "val externalId: String,",
                           "val participants: List<Party>,", "val shareBps: Long,", "val treatyId: String,"):
                self.assertIn(needle, treaty_kt)
            with open(os.path.join(out_dir, "kotlin", "states", "ReinClaimState.kt"), encoding="utf-8") as h:
                claim_kt = h.read()
            for needle in ("data class ReinClaimState(", "val reportNo: String,", "val lossCents: Long,"):
                self.assertIn(needle, claim_kt)
            with open(os.path.join(out_dir, "kotlin", "flows", "RecoveryBookingFlow.kt"), encoding="utf-8") as h:
                flow_kt = h.read()
            self.assertIn("class RecoveryBookingFlow(", flow_kt)
            self.assertIn(": FlowLogic<Unit>()", flow_kt)
            with open(os.path.join(out_dir, "corda_ledger.json"), encoding="utf-8") as h:
                ledger_json = json.load(h)
            self.assertEqual(len(ledger_json["states"]), 55)

    def test_migrate_from_disk_keeps_legacy_readonly(self):
        legacy = load_legacy()
        raw = json.dumps(legacy, indent=1, sort_keys=True).encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            legacy_path = os.path.join(tmp, "chain_kv.json")
            with open(legacy_path, "wb") as handle:
                handle.write(raw)
            os.chmod(legacy_path, 0o444)
            try:
                report = mig.migrate_from_disk(legacy_path, os.path.join(tmp, "out"))
                with open(legacy_path, "rb") as handle:
                    after = handle.read()
            finally:
                os.chmod(legacy_path, 0o666)
        self.assertTrue(report["legacy_file_unchanged"])
        self.assertEqual(after, raw)
        self.assertEqual(report["legacy_file_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertTrue(report["balance"]["ok"])
        self.assertTrue(report["dual_run"]["ok"])
        self.assertTrue(report["vouchers"]["ok"])


SUITES = ["Suite01Org", "Suite02Treaty", "Suite03Share", "Suite04Claims", "Suite05Reserve",
          "Suite06Net", "Suite07Recon", "Suite08Dispute", "Suite09Batch", "Suite10Migration"]


if __name__ == "__main__":
    unittest.main()
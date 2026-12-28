#!/usr/bin/env python3
"""Deterministic synthetic seed generator for the ReinLedger migration task.
All parties, treaties, claims, vouchers and accounts are fictional.
Run: python3 seed/gen_seed.py   (writes seed/seed.json and legacy/chain_kv.json)"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(APP, "tools"))
from reinlib import canonical_hash  # noqa: E402

SEED = 20261228

ORGS = {
    "CED-01": {"org_id": "CED-01", "name": "Cedent Alpha (synthetic)", "role": "cedent", "status": "active",
               "cert_expires_seq": 9999, "treaties": ["T-0001", "T-0002"]},
    "CED-02": {"org_id": "CED-02", "name": "Cedent Beta (synthetic)", "role": "cedent", "status": "active",
               "cert_expires_seq": 600, "treaties": ["T-0003"]},
    "CED-03": {"org_id": "CED-03", "name": "Cedent Revoked (synthetic)", "role": "cedent", "status": "revoked",
               "cert_expires_seq": 9999, "treaties": ["T-0004"]},
    "RE-01": {"org_id": "RE-01", "name": "Reinsurer Gamma (synthetic)", "role": "reinsurer", "status": "active",
              "cert_expires_seq": 9999, "treaties": ["T-0001", "T-0002", "T-0003", "T-0004"]},
    "RE-02": {"org_id": "RE-02", "name": "Reinsurer Delta (synthetic)", "role": "reinsurer", "status": "suspended",
              "cert_expires_seq": 9999, "treaties": ["T-0004"]},
    "BRK-01": {"org_id": "BRK-01", "name": "Broker Epsilon (synthetic)", "role": "broker", "status": "active",
               "cert_expires_seq": 900, "treaties": ["T-0001", "T-0002", "T-0003", "T-0004"]},
    "ARB-01": {"org_id": "ARB-01", "name": "Arbitration Panel (synthetic)", "role": "arbiter", "status": "active",
               "cert_expires_seq": 9999, "treaties": ["T-0001", "T-0002", "T-0003", "T-0004"]},
}

TREATY_VERSIONS = [
    ("T-0001", 1, {"share_bps": 3750, "limit_cents": 9000000, "attachment_cents": 100000, "stop_loss_cents": 25000000}, "CED-01"),
    ("T-0001", 2, {"share_bps": 4000, "limit_cents": 12000000, "attachment_cents": 100000, "stop_loss_cents": 25000000}, "CED-01"),
    ("T-0002", 1, {"share_bps": 2500, "limit_cents": 5000000, "attachment_cents": 50000, "stop_loss_cents": 12000000}, "CED-01"),
    ("T-0002", 2, {"share_bps": 3000, "limit_cents": 6000000, "attachment_cents": 50000, "stop_loss_cents": 15000000}, "CED-01"),
    ("T-0002", 3, {"share_bps": 3000, "limit_cents": 6000000, "attachment_cents": 75000, "stop_loss_cents": 15000000}, "CED-01"),
    ("T-0003", 1, {"share_bps": 5000, "limit_cents": 4000000, "attachment_cents": 0, "stop_loss_cents": 20000000}, "CED-02"),
    ("T-0004", 1, {"share_bps": 1250, "limit_cents": 2000000, "attachment_cents": 20000, "stop_loss_cents": 6000000}, "CED-01"),
    ("T-0004", 2, {"share_bps": 1500, "limit_cents": 2500000, "attachment_cents": 20000, "stop_loss_cents": 7500000}, "CED-01"),
]

# (claim_id, report_no, treaty_id, loss_cents, age_days, reinsurer)
CLAIMS = [
    ("CLM-0001", "RPT-2026-0001", "T-0001", 8000000, 12, "RE-01"),
    ("CLM-0002", "RPT-2026-0002", "T-0001", 3450000, 31, "RE-01"),
    ("CLM-0003", "RPT-2026-0003", "T-0001", 1200000, 90, "RE-01"),
    ("CLM-0004", "RPT-2026-0004", "T-0002", 2100000, 91, "RE-01"),
    ("CLM-0005", "RPT-2026-0005", "T-0002", 740000, 180, "RE-01"),
    ("CLM-0006", "RPT-2026-0006", "T-0002", 95000, 181, "RE-01"),
    ("CLM-0007", "RPT-2026-0007", "T-0003", 5500000, 29, "RE-01"),
    ("CLM-0008", "RPT-2026-0008", "T-0003", 1000001, 45, "RE-01"),
    ("CLM-0009", "RPT-2026-0009", "T-0004", 400000, 30, "RE-01"),
    ("CLM-0010", "RPT-2026-0010", "T-0004", 2600000, 200, "RE-01"),
]

CLAUSE_BY_KEY = {}
for tid, ver, clause, ced in TREATY_VERSIONS:
    CLAUSE_BY_KEY[(tid, ver)] = clause


def claim_recovery(loss, clause):
    if loss <= clause["attachment_cents"]:
        return 0
    excess = loss - clause["attachment_cents"]
    raw = excess * clause["share_bps"] // 10000
    return min(raw, clause["limit_cents"])


def voucher_signature(voucher_id, claim_id, amount_cents, issued_seq):
    import hashlib
    text = "%s:%s:%d:%d:rein-v1" % (voucher_id, claim_id, amount_cents, issued_seq)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build():
    # recoveries use the final version of each treaty clause
    final_version = {}
    for tid, ver, _clause, _ced in TREATY_VERSIONS:
        final_version[tid] = ver
    recoveries = []
    for idx, (cid, rno, tid, loss, age, reins) in enumerate(CLAIMS, start=1):
        clause = CLAUSE_BY_KEY[(tid, final_version[tid])]
        amount = claim_recovery(loss, clause)
        recoveries.append({"recovery_id": "REC-%04d" % idx, "claim_id": cid, "treaty_id": tid,
                           "amount_cents": amount, "clause_version": final_version[tid],
                           "status": "BOOKED", "participants": ["CED-01" if tid != "T-0003" else "CED-02", reins]})
    # vouchers: confirmed portions plus pending ones
    vouchers = []
    vid = 0
    for i, rec in enumerate(recoveries):
        amt = rec["amount_cents"]
        confirmed = amt if i % 3 != 2 else amt * 3 // 5
        vid += 1
        vouchers.append({"voucher_id": "VCH-%04d" % vid, "claim_id": rec["claim_id"], "treaty_id": rec["treaty_id"],
                         "amount_cents": confirmed, "status": "CONFIRMED",
                         "issued_seq": 500 + vid, "participants": list(rec["participants"])})
        if confirmed < amt:
            vid += 1
            vouchers.append({"voucher_id": "VCH-%04d" % vid, "claim_id": rec["claim_id"], "treaty_id": rec["treaty_id"],
                             "amount_cents": amt - confirmed, "status": "ISSUED",
                             "issued_seq": 600 + vid, "participants": list(rec["participants"])})
    for v in vouchers:
        v["signature"] = voucher_signature(v["voucher_id"], v["claim_id"], v["amount_cents"], v["issued_seq"])
    # net settlement per treaty: net = recovery - fee - arrears - deposit
    nets = []
    fee_bps = {"T-0001": 25, "T-0002": 30, "T-0003": 20, "T-0004": 35}
    arrears = {"T-0001": 120000, "T-0002": 45000, "T-0003": 0, "T-0004": 8000}
    deposit = {"T-0001": 250000, "T-0002": 100000, "T-0003": 50000, "T-0004": 20000}
    for n, tid in enumerate(["T-0001", "T-0002", "T-0003", "T-0004"], start=1):
        total = sum(r["amount_cents"] for r in recoveries if r["treaty_id"] == tid)
        fee = total * fee_bps[tid] // 10000
        net = total - fee - arrears[tid] - deposit[tid]
        direction = "RECEIVABLE" if net > 0 else ("PAYABLE" if net < 0 else "NIL")
        nets.append({"net_id": "NET-%04d" % n, "treaty_id": tid, "recovery_cents": total, "fee_bps": fee_bps[tid],
                     "fee_cents": fee, "arrears_cents": arrears[tid], "deposit_cents": deposit[tid],
                     "net_cents": net, "direction": direction,
                     "participants": ["CED-01" if tid != "T-0003" else "CED-02", "RE-01"]})
    opening = {"ACCT-CASH": 5000000, "ACCT-CED-01": 50000000, "ACCT-CED-02": 30000000,
               "ACCT-RE-01": 80000000, "ACCT-RE-02": 20000000, "ACCT-BRK-01": 10000000}
    closing = dict(opening)
    txs = []
    entries = []
    prev_hash = "GENESIS"

    def add_tx(family, action, state_type, payload, amount=0, debit=None, credit=None):
        seq = len(txs) + 1
        tx = {"tx_id": "TX-%04d" % seq, "seq": seq, "family": family, "action": action,
              "state_type": state_type, "address": "%s:%04d" % (state_type, seq),
              "payload": payload, "amount_cents": amount,
              "debit_account": debit, "credit_account": credit}
        txs.append(tx)
        nonlocal prev_hash
        entry = {"address": tx["address"], "seq": seq, "state_type": state_type, "payload": payload,
                 "prev_hash": prev_hash}
        entry["state_hash"] = canonical_hash({"address": entry["address"], "seq": seq, "payload": payload,
                                              "prev_hash": prev_hash, "state_type": state_type})
        prev_hash = entry["state_hash"]
        entries.append(entry)

    for tid, ver, clause, ced in TREATY_VERSIONS:
        payload = dict(clause)
        payload.update({"treaty_id": tid, "version": ver, "status": "FROZEN",
                        "participants": [ced, "RE-01", "BRK-01"]})
        action = "create" if ver == 1 else "amend"
        add_tx("treatyd", action, "treaty", payload)
    for cid, rno, tid, loss, age, reins in CLAIMS:
        ced = "CED-01" if tid != "T-0003" else "CED-02"
        payload = {"claim_id": cid, "report_no": rno, "treaty_id": tid, "loss_cents": loss,
                   "age_days": age, "status": "REGISTERED", "participants": [ced, reins]}
        add_tx("claimd", "register", "claim", payload)
        amended = dict(payload); amended["status"] = "ASSESSING"
        add_tx("claimd", "assess", "claim", amended)
    for rec in recoveries:
        amt = rec["amount_cents"]
        ced_acct = "ACCT-CED-01" if rec["treaty_id"] != "T-0003" else "ACCT-CED-02"
        payload = {"recovery_id": rec["recovery_id"], "claim_id": rec["claim_id"], "treaty_id": rec["treaty_id"],
                   "amount_cents": amt, "status": "BOOKED", "participants": list(rec["participants"])}
        add_tx("netd", "book_recovery", "recovery", payload, amt, "ACCT-RE-01", ced_acct)
        closing["ACCT-RE-01"] -= amt; closing[ced_acct] += amt
    for v in vouchers:
        ced_acct = "ACCT-CED-01" if v["treaty_id"] != "T-0003" else "ACCT-CED-02"
        payload = {"voucher_id": v["voucher_id"], "claim_id": v["claim_id"], "treaty_id": v["treaty_id"],
                   "amount_cents": v["amount_cents"], "status": v["status"], "issued_seq": v["issued_seq"],
                   "signature": v["signature"], "participants": list(v["participants"])}
        if v["status"] == "CONFIRMED":
            add_tx("netd", "upgrade_voucher", "voucher", payload, v["amount_cents"], "ACCT-RE-01", ced_acct)
            closing["ACCT-RE-01"] -= v["amount_cents"]; closing[ced_acct] += v["amount_cents"]
        else:
            add_tx("netd", "issue_voucher", "voucher", payload)
    for net in nets:
        ced_acct = "ACCT-CED-01" if net["treaty_id"] != "T-0003" else "ACCT-CED-02"
        payload = {"net_id": net["net_id"], "treaty_id": net["treaty_id"], "recovery_cents": net["recovery_cents"],
                   "fee_bps": net["fee_bps"], "fee_cents": net["fee_cents"], "arrears_cents": net["arrears_cents"],
                   "deposit_cents": net["deposit_cents"], "net_cents": net["net_cents"],
                   "direction": net["direction"], "participants": list(net["participants"])}
        amt = net["net_cents"]
        if amt > 0:
            debit, credit, post = "ACCT-RE-01", ced_acct, amt
        elif amt < 0:
            debit, credit, post = ced_acct, "ACCT-RE-01", -amt
        else:
            debit, credit, post = None, None, 0
        if post != 0:
            add_tx("netd", "settle_net", "net", payload, post, debit, credit)
            closing[debit] -= post; closing[credit] += post
        else:
            add_tx("netd", "settle_net", "net", payload)
    meta = {"chain": "sawtooth", "family": "reinledger", "seed": SEED, "sawtooth_version": "1.2",
            "height": len(txs), "opening_balances": opening, "closing_balances": dict(sorted(closing.items())),
            "voucher_confirmed_total_cents": sum(v["amount_cents"] for v in vouchers if v["status"] == "CONFIRMED"),
            "recovery_total_cents": sum(r["amount_cents"] for r in recoveries)}
    meta["merkle_root"] = canonical_hash([e["state_hash"] for e in entries])
    legacy = {"meta": meta, "entries": entries, "txs": txs}

    # three-way reconciliation fixture: 6 matched lines + 4 difference kinds
    policy = [{"key": "PAY-0001", "amount_cents": 1200000}, {"key": "PAY-0002", "amount_cents": 850000},
              {"key": "PAY-0003", "amount_cents": 420000}, {"key": "PAY-0004", "amount_cents": 975000},
              {"key": "PAY-0005", "amount_cents": 310000}, {"key": "PAY-0006", "amount_cents": 640000},
              {"key": "PAY-0007", "amount_cents": 500000}, {"key": "PAY-0008", "amount_cents": 220000},
              {"key": "PAY-0009", "amount_cents": 300000}, {"key": "PAY-0010", "amount_cents": 180000}]
    ledger = [{"key": "PAY-0001", "amount_cents": 1200000}, {"key": "PAY-0002", "amount_cents": 850000},
              {"key": "PAY-0003", "amount_cents": 420000}, {"key": "PAY-0004", "amount_cents": 975000},
              {"key": "PAY-0005", "amount_cents": 310000}, {"key": "PAY-0006", "amount_cents": 640000},
              {"key": "PAY-0007", "amount_cents": 500000}, {"key": "PAY-0008", "amount_cents": 219000},
              {"key": "PAY-0009", "amount_cents": 300000}, {"key": "PAY-0010", "amount_cents": 180000}]
    bank = [{"key": "PAY-0001", "amount_cents": 1200000}, {"key": "PAY-0002", "amount_cents": 849000},
            {"key": "PAY-0003", "amount_cents": 420000}, {"key": "PAY-0004", "amount_cents": 975000},
            {"key": "PAY-0005", "amount_cents": 310000}, {"key": "PAY-0006", "amount_cents": 640000},
            {"key": "PAY-0007", "amount_cents": 480000}, {"key": "PAY-0009", "amount_cents": 300000},
            {"key": "PAY-0010", "amount_cents": 180000}]
    seed = {"seed": SEED, "synthetic": True, "orgs": ORGS,
            "treaties": [{"treaty_id": tid, "version": ver, "clause": dict(clause), "cedent": ced}
                         for tid, ver, clause, ced in TREATY_VERSIONS],
            "claims": [{"claim_id": cid, "report_no": rno, "treaty_id": tid, "loss_cents": loss,
                        "age_days": age, "reinsurer": reins, "cedent": "CED-01" if tid != "T-0003" else "CED-02"}
                       for cid, rno, tid, loss, age, reins in CLAIMS],
            "recoveries": recoveries, "vouchers": vouchers, "nets": nets,
            "recon": {"policy_lines": policy, "ledger_lines": ledger, "bank_lines": bank},
            "dispute": {"dispute_id": "DSP-0001", "recovery_id": recoveries[1]["recovery_id"],
                        "original_amount_cents": recoveries[1]["amount_cents"],
                        "award_cents": recoveries[1]["amount_cents"] - 25000,
                        "reason": "synthetic quota-share review",
                        "evidence": {"panel": "ARB-01", "case": "ARB-2026-0001", "finding": "recalculate share"}}}
    return seed, legacy


def main():
    seed, legacy = build()
    with open(os.path.join(HERE, "seed.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(seed, f, indent=1, sort_keys=True)
        f.write("\n")
    legacy_dir = os.path.join(APP, "legacy")
    os.makedirs(legacy_dir, exist_ok=True)
    with open(os.path.join(legacy_dir, "chain_kv.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(legacy, f, indent=1, sort_keys=True)
        f.write("\n")
    from reinlib import canonical_hash as ch
    print("SEED_OK seed=%d txs=%d entries=%d merkle_root=%s" % (SEED, len(legacy["txs"]), len(legacy["entries"]), ch(legacy)[:16]))


if __name__ == "__main__":
    main()
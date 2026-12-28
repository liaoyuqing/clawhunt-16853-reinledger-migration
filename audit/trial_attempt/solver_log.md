# ReinLedger trial solver log

- Start (UTC): 2026-12-28T09:27:18.364Z
- End (UTC): 2026-12-28T09:43:49.535Z
- Tool steps (run_code invocations, including this log-writing call): 21
- Waiting / blocking: none (no user input, sleep or background-job wait; every command ran to completion)
- Token usage: tokens: not exposed

## Files written
- app/reinledger/__init__.py (skeleton updated: ReinError with str(detail), plus re-exports)
- app/reinledger/common.py
- app/reinledger/orgs.py
- app/reinledger/treaty.py
- app/reinledger/share.py
- app/reinledger/claims.py
- app/reinledger/reserve.py
- app/reinledger/net.py
- app/reinledger/recon.py
- app/reinledger/dispute.py
- app/reinledger/batch.py
- app/reinledger/migration.py
- smoke/test_reinledger.py (own stdlib smoke suite)
- solver_log.md (this file)

No files were written under app/legacy, app/seed, app/corda or app/tools. Note: early dual_run runs let Python create app/legacy/processors/__pycache__; bytecode writes were then disabled inside migration._run_legacy_side and that generated cache was removed. The app/tools/__pycache__/reinlib.cpython-311.pyc file pre-existed at start and was not touched.

## Written file listing (relative to trial)
```
rel                         Length
---                         ------
app\reinledger\__init__.py    1009
app\reinledger\batch.py       3894
app\reinledger\claims.py      2253
app\reinledger\common.py      1241
app\reinledger\dispute.py     4804
app\reinledger\migration.py  14737
app\reinledger\net.py         1098
app\reinledger\orgs.py        1078
app\reinledger\recon.py       2016
app\reinledger\reserve.py     2372
app\reinledger\share.py       1298
app\reinledger\treaty.py      3309
smoke\test_reinledger.py     41953
```

## Smoke commands and results
1. `python smoke/test_reinledger.py` (cwd = trial)
   -> SMOKE OK: 387 checks passed (exit code 0)
   Covers: canonical JSON/hash; org admission and error order; treaty freeze/amend/hash lineage/deep copies; share rounding and stop-loss caps; claim registry/state machine/copies; reserve accrual/reversal; net recovery directions; all recon classifications and parked sums; dispute freeze/award/hash chain and tamper detection; batch settle/replay/conflict/sequence/confirmations/rollback/reorg; migration mapping, ledger, balance check, voucher signatures, dual-run result and count mismatches, Kotlin rendering, out_dir artifacts, migrate_from_disk; seeded org/treaty/claim/net/dispute/recon fixtures.
2. `python -m compileall -q app\reinledger`
   -> compile_exit=0
3. Seeded snapshot evidence (from the smoke suite and a direct summary run):
```
legacy_sha256=dba2b7afb8aa7a12e64009038209d7ca630801c4c593205b5cf209558c54c46c
legacy_file_bytes_sha256=f5850e04498bb2d8cdd12f52db84cb53bda2012739208e02e24c51c280868abb
states=55 flows=55
```
   - build_ledger(legacy): states=55, flows=55 (5 state classes, 8 unique flow names)
   - balance_check: checked=24, ok=True, mismatches=[]
   - verify_vouchers: checked=13, confirmed_total_cents=9245800, ok=True, mismatches=[]
   - dual_run: matched=55, ok=True, mismatches=[]
   - migrate(): legacy_readonly=True, legacy_sha256 above; migrate_from_disk: legacy_file_unchanged=True and legacy_file_sha256 equals the file-bytes SHA-256 above
4. `python tools/selfcheck.py` was attempted only as an extra environment check (with PYTHONDONTWRITEBYTECODE=1). It is a Linux-oriented boot check and fails in this Windows workspace for environment reasons: without legacy/processors on PYTHONPATH it cannot import treatyd, and with it the script fails at os.getuid (not available on Windows). This is unrelated to the reinledger package and was not used as a pass criterion.

## Protected-directory audit
Final __pycache__ directories under app/legacy, app/seed, app/corda, app/tools:
```
E:\AI接单\tools\_tmp\16853\trial\app\tools\__pycache__
```
(app/tools/__pycache__/reinlib.cpython-311.pyc existed before work began; no legacy/seed/corda caches remain.)

## Notes
- Python 3.11, standard library only, no network access used.
- Legacy snapshot was treated as read-only; migrate()/migrate_from_disk() were verified not to change its canonical hash or file bytes.
- A temporary out_dir under the OS temp folder from an early manual migration run was removed.

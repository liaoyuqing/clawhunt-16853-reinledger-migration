# ReinLedger 里程碑拆解与检查点

主线：**批次迁移与凭证升级**——把旧链（Sawtooth 1.2 快照 `legacy/chain_kv.json`）中的条约条款、赔案、摊回状态与凭证逐笔映射到 Corda 状态/流与目标账本，逐笔余额校验、双跑对账、旧链只读；**异常回滚**（确认深度内重组回滚、争议冻结与仲裁改判）作为必须覆盖的验收场景。依赖图定义在 [`plan/dag.json`](dag.json)，由 `rein/dagcheck.py` 校验无环并实跑 10 个检查。

## 依赖图（最长链 9 站）

```text
legacy-freeze ──> org ──> treaty ──> claims ──> recovery ──> net ──> recon ──> audit ──> cutover
                   │          │          │           │                     ▲
                   └──> dispute <─────────┘           └──> (cutover)      │
                        └──────────────────────────────────────────────────┘
```

边列表（from → to）：
`legacy-freeze→org`、`legacy-freeze→treaty`、`org→treaty`、`org→claims`、`treaty→claims`、`treaty→recovery`、`claims→recovery`、`recovery→net`、`net→recon`、`org→dispute`、`recovery→dispute`、`recon→audit`、`dispute→audit`、`recovery→cutover`、`net→cutover`、`recon→cutover`、`audit→cutover`。共 10 节点、17 边，无环。

## 各站检查点

每个检查点都是一条可执行命令（`dagcheck` 实际执行），通过线为 stdout 中的 `Mxx_OK` 且退出码 0，证据落在 `proof/A4/checks/`。`REIN_APP` 由 `dagcheck` 指向装有参考解的工作区副本。

| 站 | 里程碑 | 验证命令 | 合格线（通过线示例） | 证据路径 |
| --- | --- | --- | --- | --- |
| 1 | 旧站冻结 | `python3 rein/milestones/m01_legacy_freeze.py` | `M01_OK txs=55 entries=55 chain_ok=True merkle_ok=True ...` | `proof/A4/checks/m01_legacy_freeze.json` |
| 2 | 组织准入 | `python3 rein/milestones/m02_org.py` | `M02_OK allowed=5 denied=5 wrong=0` | `proof/A4/checks/m02_org.json` |
| 3 | 条约条款版本 | `python3 rein/milestones/m03_treaty.py` | `M03_OK treaties=4 versions=8 dup_rejected=True` | `proof/A4/checks/m03_treaty.json` |
| 4 | 赔案登记与状态 | `python3 rein/milestones/m04_claims.py` | `M04_OK claims=10 dup_rejected=True skip_rejected=True back_rejected=True` | `proof/A4/checks/m04_claims.json` |
| 5 | 摊回与凭证升级 | `python3 rein/milestones/m05_recovery.py` | `M05_OK recoveries=10 matched=10 vouchers=13 confirmed_total=9245800` | `proof/A4/checks/m05_recovery.json` |
| 6 | 净额抵销 | `python3 rein/milestones/m06_net.py` | `M06_OK nets=4 matched=4 payable_ok=True nil_ok=True` | `proof/A4/checks/m06_net.json` |
| 7 | 三单对账 | `python3 rein/milestones/m07_recon.py` | `M07_OK matched=7 diffs=3 parked=241000` | `proof/A4/checks/m07_recon.json` |
| 8 | 争议冻结与仲裁改判 | `python3 rein/milestones/m08_dispute.py` | `M08_OK frozen_blocked=True awards=1 chain=2 verify=True tamper_detected=True` | `proof/A4/checks/m08_dispute.json` |
| 9 | 判分与审计复核 | `python3 rein/milestones/m09_audit.py` | `M09_OK verdict=ok mutants=34/34 probes=10/10 trial=ok` | `proof/A4/checks/m09_audit.json` |
| 10 | 割接迁移 | `python3 rein/milestones/m10_cutover.py` | `M10_OK states=55 flows=55 balance=ok dual_run=55 vouchers=ok legacy_readonly=True ...` | `proof/A4/checks/m10_cutover.json` |

## 每步轨迹记录

`rein/trace_replay.py` 按拓扑顺序执行 10 个检查点两遍，逐步记录 `ts_utc`（UTC 时刻）、`wait_ms`（等待子进程返回的实测毫秒）、`tokens`（确定性脚本为 0）、`artifact_sha256`（证据文件哈希）到 `plan/trace.jsonl`，并比较两遍产物哈希完全一致，证明按原种子可重放。汇总写 `proof/A4/trace_replay.json`。

## 一键验证

```text
python3 rein/dagcheck.py --root .
python3 rein/trace_replay.py --root .
```

期望输出：`MAP_OK nodes=10 checks=10/10 cycles=0` 与 `TRACE_OK steps=10 replay_equals=1 tokens=0`。

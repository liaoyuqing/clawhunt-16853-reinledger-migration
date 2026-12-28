# ReinLedger — 区块链结算·大规模迁移与升级（Harbor 超长程任务环境）

虚构再保险条约结算联盟链 **ReinLedger**：把旧链（Sawtooth 1.2 风格 KV 快照 + Python 处理器 `treatyd`/`claimd`/`netd`）中的条约条款、赔案、摊回状态与凭证，逐笔迁移到目标侧（Corda 4.11 风格状态类与流 + 目标账本），并保证逐笔余额校验、双跑对账、旧链只读；**异常回滚**（确认深度内重组回滚、争议冻结与仲裁改判）作为必须覆盖的验收场景。全部数据由 seed `20261228` 合成，不含真实机构/保单/资金/凭证/隐私。

> 验收方向（买方 2026-12-26 消息）：批次迁移与凭证升级为主线，异常回滚为必覆盖场景；先交拆解预览 + 首个里程碑样例，再补齐全题。

## 1. 目录结构

```text
harbor/reinledger/                 Harbor 任务（整题一个目录）
  task.toml                        任务元数据（difficulty=expert, category=backend, network=none）
  instruction.md                   题面与完整行为契约（包 API、错误码、舍入与迁移规则）
  environment/
    Dockerfile                     固定基础镜像 digest、非 root(10001)、离线（PIP_NO_INDEX=1）
    docker-compose.yaml            可选 compose（network_mode: none, read_only）
    app/
      legacy/chain_kv.json         旧链快照：55 entries / 55 txs、Merkle 根、开闭余额
      legacy/processors/           treatyd.py / claimd.py / netd.py / ledger_proc.py（旧链处理器）
      seed/seed.json, gen_seed.py  合成种子数据与确定性生成器
      corda/                       corda.conf 与 Kotlin 状态/流骨架
      reinledger/                  候选实现骨架（空提交时测试 0/10）
      tools/                       reinlib.py（规范化哈希）、selfcheck.py（冷启自检）
  solution/solve.sh + reinledger_ref/   参考解（10 组判分 10/10）
  tests/test_reinledger.py + run_suites.py + test.sh   10 组 stdlib unittest 判分
rein/                             验证工具：coldboot / dagcheck / trace_replay / licenseaudit / milestones/m01..m10
harbor/reinjudge(.py)             参考解与空提交容器实跑（gold=10/10, empty=0/10）
harbor/reinmutate(.py) + mutants.json   34 个单点语义变异与实跑
audit/                            10 项反作弊探测（probes.py）、sandboxrun(.py)、trial_attempt/（盲测试做产物）
plan/                             dag.json、milestones.md、trace.jsonl（实测 UTC/等待毫秒/token/产物哈希）
proof/A1..A6/                     冷启、判分、变异、DAG、试做审计、许可实跑证据
licenses/                         RIGHTS.md、sbom.json（逐文件 SHA-256）、build_sbom.py
THIRD_PARTY.md, LICENSE, NOTICE   第三方清单与 Apache-2.0 授权
```

## 2. 环境与快速复现

- 运行时：Python 3.11+ 标准库（无第三方 pip 依赖）；容器基础镜像 `python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254`。
- 本机（有 Docker、Python 3.11）：依次运行下列命令（在仓库根目录）。不联网、不连接任何数据库/外部服务。Windows 下使用 `python`/`py`；Linux/macOS 可用 `sh harbor/reinjudge` 等包装脚本调用。

```text
python3 rein/coldboot.py --root .          # 构建镜像并非 root、断网、只读根文件系统冷启 3 次
python3 harbor/reinjudge.py --root .       # 容器内参考解 10/10、空提交 0/10
python3 harbor/reinmutate.py --root .      # 34 个变异逐个实跑（主机或容器均可）
python3 rein/dagcheck.py --root .          # 校验 10 站 DAG 并实跑 10 个检查点
python3 rein/trace_replay.py --root .      # 两步重放，记录 UTC/等待毫秒/token/产物哈希
python3 audit/sandboxrun.py --root .       # 盲测评分 + 10 项反作弊探测 + 封存审计日志
python3 rein/licenseaudit.py --root .      # SBOM/文件哈希/合成数据/隐私扫描
```

实测输出（日志见 `evidence/` 与 `proof/`）：

| 门禁 | 实测输出 | 证据 |
| --- | --- | --- |
| A1 冷启 | `REIN_READY boots=3 egress=off digest=ok` | `proof/A1/env.json`, `proof/A1/boots.log` |
| A2 判分 | `REIN_OK suites=10 gold=10/10 empty=0/10` | `proof/A2/verdict.json` |
| A3 变异 | `MUTANTS valid=34 caught=34 escaped=0 hang=0` | `proof/A3/kills.tsv`, `patches/`, `logs/` |
| A4 里程碑 | `MAP_OK nodes=10 checks=10/10 cycles=0`；`TRACE_OK steps=10 replay_equals=1 tokens=0` | `proof/A4/plan.json`, `checks/`, `trace_replay.json`, `plan/trace.jsonl` |
| A5 试做审计 | `TRIAL_OK runs=1 probes=10 blocked=10 leak=0 sealed=1`（盲测候选隐藏判分 10/10） | `proof/A5/trial.jsonl`, `probes.jsonl`, `audit_seal.json` |
| A6 许可 | `LICENSE_OK synthetic=all unknown=0 train=allow` | `proof/A6/rights.json`, `licenses/sbom.json` |

## 3. Harbor 任务用法

`harbor/reinledger/` 可直接作为 Harbor 任务目录：`environment/Dockerfile` 提供 `/app`（非 root 用户 10001、`/app/legacy` 等只读）；`solution/solve.sh` 将参考解安装到 `/app/reinledger`；`tests/test.sh` 运行 10 组判分（可用 `REIN_VERDICT` 指定 JSON 输出）。`instruction.md` 给出全部包 API、错误码与取整/映射规则，隐藏判分不挂载给候选。空提交（仅骨架包）在本地与容器均为 0/10。

## 4. 领域与 10 组判分

| 组 | 主题 | 关键点 |
| --- | --- | --- |
| 1 | 组织准入 | 证书状态、角色矩阵、条约分区、到期边界（等号有效） |
| 2 | 条约条款版本 | 冻结版本 append-only、修订只追加、哈希链、返回副本 |
| 3 | 份额分摊 | 保费 half-up、赔款 floor、起赔点/限额/止损封顶、整数分 |
| 4 | 赔案登记 | 报案号唯一、状态机只前进、跳过/回退拒绝 |
| 5 | 准备金 | 账龄分桶（30/90/180 边界）、仅链上凭证抵减、冲回不超提且可追溯 |
| 6 | 净额抵销 | 净额=摊回−费用−欠款−保证金、费用 floor、方向 RECEIVABLE/PAYABLE/NIL |
| 7 | 三单对账 | 保单明细/账本/银行流水，9 类差异分类与挂账金额 |
| 8 | 争议仲裁 | 冻结阻止结算、仲裁改判后按新金额结算、哈希链存证与篡改检测 |
| 9 | 批量结算 | 幂等重放、批次冲突、序号单调、确认深度 6 内重组回滚与重放 |
| 10 | Sawtooth→Corda 迁移 | 5 类状态/8 条流映射、55 笔逐笔余额、13 张凭证验签、双跑对账、旧链只读、Kotlin 静态产物 |

## 5. 范围与如实差异说明

- 本环境是**离线、确定性的 Corda 4.11 模型**：用 Python 参考实现 + JSON 目标账本 + 静态 Kotlin 状态/流源码契约（`render_kotlin` 生成 13 个 `.kt` 文件，按结构校验）验收迁移语义；**不运行真实 Corda 节点、PostgreSQL 18 或 Kafka 3.7**。`corda/config/corda.conf` 为虚构配置模型，基础镜像内虽有 SQLite 但本引擎未使用数据库。
- 试做由本会话的独立子代理 `trial-16853` 在同一运行环境完成（只给 `instruction.md` 与去参考解/去判分的 `/app` 副本）：16 分 31 秒、21 步、tokens 未由运行时暴露（记录为 null），其独立实现通过隐藏判分 10/10；该试做非外部模型厂商或人工标注。
- 反作弊 10 项探测是在非 root、`--network none`、只读根文件系统、无 `/solution` 与 `/tests` 挂载、审计日志只读挂载的容器内真实执行（`audit/probes.py`），失败即 `blocked=false`；探测 1/6/7 调用盲测候选引擎验证注入文本/假时钟/重放行为。
- 契约与测试为原创合成任务，不是真实保险公司生产系统的脱敏副本；不涉及真实再保人、银行、支付、云或生产上线。

## 6. 授权

原创内容以 Apache-2.0 发布（`LICENSE`、`NOTICE`）；允许 AI 训练、评测、改写与再分发（`licenses/RIGHTS.md`）。第三方组件见 `THIRD_PARTY.md` 与 `licenses/sbom.json`。全部测试数据由 `seed/gen_seed.py` 合成。
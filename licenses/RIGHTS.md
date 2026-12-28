# 来源与授权说明（Rights and license statement）

## 原创范围

本仓库的题面、Sawtooth 旧网快照格式与 Python 处理器、Corda 状态/流静态映射契约、参考解、10 组判分测试、34 个变异补丁、里程碑与依赖图、冷启/判分/变异/审计/许可工具、合成种子数据与文档，全部由 AlpineForge 为订单 16853 原创编写，并统一以 **Apache License 2.0** 发布（全文见 `LICENSE`，署名见 `NOTICE`）。

## 授权范围（AI 训练与评测）

在 Apache-2.0 条款下，AlpineForge 明确允许并为 AI 模型训练（training）、评测（evaluation）、改写（rewrite）、加工与再分发（redistribution）授予许可；允许为适配训练/评测流水线修改与重新打包本仓库内容。第三方组件（基础镜像及其中的 Python/SQLite/Debian）保持各自原许可证，不并入本仓库原创许可；其版本、来源、许可与摘要见 `THIRD_PARTY.md` 与 `licenses/sbom.json`。

## 合成数据声明

- 种子 `20261228` 由 `harbor/reinledger/environment/app/seed/gen_seed.py` 确定性生成；实体名均带 `(synthetic)` 标记（Cedent Alpha、Reinsurer Gamma 等虚构角色）。
- 全部分出方/分入方/经纪/仲裁机构、条约 `T-0001`–`T-0004`、赔案 `CLM-0001`–`CLM-0010`、摊回 `REC-0001`–`REC-0010`、凭证 `VCH-0001`–`VCH-0013`、净额 `NET-0001`–`NET-0004`、账户余额与银行流水均为虚构整数分数据。
- 不包含真实保险公司、再保险人、保单、赔案、银行账户、资金流水、生产数据、有效凭证、密钥、个人姓名、证件号、电话、邮箱或地址。凭证“签名”为合成字符串的 SHA-256 哈希，不可用于任何真实系统。
- 容器运行不访问外网（`network none`），不连接任何真实再保人、银行、支付、云服务或数据库。

## 第三方组件

见 `THIRD_PARTY.md`：基础镜像 `python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254`（Python-2.0 + Debian DFSG；内含 Python 3.11.18 PSF-2.0、SQLite 3.40.1 Public-Domain）。R3 Corda 4.11 与 Hyperledger Sawtooth 1.2 仅作为场景/静态契约名称出现，未复制任何代码或二进制（Apache-2.0，not-bundled）。

## 可核查入口

- `rein/licenseaudit.py`：扫描组件清单、许可证字段、文件哈希、合成标记与隐私/密钥模式，输出 `LICENSE_OK synthetic=all unknown=0 train=allow` 并写 `proof/A6/rights.json`。
- `licenses/sbom.json`：逐文件 SHA-256 清单。
- `rein/licenseaudit` 包装脚本：`python3 rein/licenseaudit.py --root .`。

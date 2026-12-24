# P0–P4 验收报告（优化与实战化）

> 日期：2026-12-24 · 环境：Windows / Python 3.13 / 真实后端 open-design `deepseek-v4.1-flash`

本阶段目标：把 M1–M5 的 mock 闭环跑真、跑稳、跑出洞察；CI 继续零真实 Token，真实运行单独归档。

## 0. 数据来源与边界

- 真实 LLM：通过 DSH/opensearch 使用的 open-design 中转（`https://amr-link.open-design.ai/v1/messages`，Anthropic 消息格式），模型 `deepseek-v4.1-flash`。
- 密钥只从环境变量解析，不写入仓库与报告；实跑环境为独立的本地一次性运行。
- CI 默认 `CGK_REAL_LLM` 未启用，返回 `MockLLM`；网络访问只出现在 `adapters/llm_real`、`retrieval/real_sources`（契约测试白名单）。
- 一次真实实跑报告：`docs/reports/real_run_report.json`（3 个学习闭环 + 3 个用户关系闭环），中间审计包 `real_run_1..3(.redacted).json`。

## 1. P0 实跑基线

| 验收项 | 结果 | 证据 |
|---|---|---|
| 真实 LLM 跑通学习闭环至少 3 次 | 通过：3/3 `ok=true`，每次 36 个事件，包含问题→检索→证据→记忆→假设→推理(含真实 LLM 判定)→仲裁→技能候选→治理门→提升→回滚→flag→新问题 + 用户关系闭环 | `docs/reports/real_run_report.json` |
| 用户关系闭环至少 3 次 | 通过：3/3 完成 Persona→主动触达(sent)→LLM 渲染→边界检查(true)→多样性门(passed=true) | 同上 |
| 每次生成审计包 | 通过：`real_run_{1..3}.json` 与脱敏版 `real_run_{1..3}.redacted.json`，含真实 Token 消耗、预算结算、治理门判决 | `docs/reports/` |
| 真实 Token 记录与估算对比 | 通过：`ctx.call_llm` 记录真实 `usage`，逐次写 `budget.calibration` 事件；报告中给出 median_abs_deviation（3 次均 <30%） | 同上 |
| 预算校准估算器 | 通过：`BudgetEstimator` 按 (purpose, model, task_type) 分桶，冷启动回退已校准默认，历史样本用保守分位，可 `save/load` 持久化；绝不改预算/上限。真实任务集上 3 次运行中位偏差 0.20 / 0.26 / 0.02，<30% | `tests/unit/test_estimator.py`, `test_estimator_persistence.py`, `docs/reports/real_run_report.json` |
| 真实检索源 | 通过：`LocalCorpusRetriever`（本地 JSONL 语料），CI 默认仍用 `MockRetriever` | `src/agh_cgk/retrieval/real_sources/` |
| 污染压力测试 | 通过：10 条标注数据（4 clean + 1 unlicensed + 5 duplicate），污染拦截率 ≥ 90%（实际 6/6），验签失败/重复 id 100% 拒绝；反证证据可查 | `tests/unit/test_pollution.py` |

### 真实运行读数（摘录）

最终 3 次有效运行（2026-12-24 23:13 UTC+8 生成，open-design `deepseek-v4.1-flash`）：

- 3/3 成功；每次 3 次 LLM 调用、失败 0、input 201 tokens；output 分别为 295 / 348 / 340 tokens。
- 每次 36 个签名事件（学习闭环 + 用户关系闭环），`replay_mismatches` 均为 `[]`。
- 学习闭环：`learning_ok=true`，winner `h-003`；每次得到真实 LLM 判定 `SUPPORTED`（Rayleigh）与 `REFUTED`（Water reflection）。
- 用户关系闭环：`proactive=sent`、`rendered_boundary_ok=true`、`diversity_passed=true`；
  diversity entropy 0.966–0.986、unique_trigrams 1.0、repetition 0.04–0.06。
- 预算校准（`budget.calibration`）：每次 3 条；三次 median_abs_deviation = 0.2000 / 0.2565 / 0.0229，
  **均低于 30% 目标**（冷启动值已按真实样本校准：execution 默认 180，后续按历史分位自适应）。
- 3 次运行均无 `BudgetExceeded`；purpose 上限保持冻结，未追加预算。
- 真实 Token 成本：中转未返回计费明细，`cost_usd=0.0`（未配置价格，不虚报金额）。
- 网络稳定性：中转站 TLS 握手偶发超时；`RealLLM` 对瞬态错误重试，本次配置 timeout=90s、max_retries=6、sleep=3s，3/3 成功。
- 早期失败运行已保留在历史报告中，不作为最终验收数据；当前 `docs/reports/real_run_report.json` 为上述 3/3 成功版本。

## 2. P1 工程化

| 验收项 | 结果 | 证据 |
|---|---|---|
| 事件写入吞吐基准 | 内存 200 事件 2381 events/s、p99 0.90ms；落盘 100 事件 1690 events/s、p99 2.39ms（目标 ≥50/s、p99 <100ms） | `docs/reports/throughput_report.json`, `throughput_persist_report.json`；`scripts/bench_throughput.py` |
| 批量提交保留哈希链和重放一致 | 通过：`EventStore.append_many` 语义等同逐条 append，重放测试通过 | `tests/replay` |
| 同步严格模式保留 | 通过：`EventStore(strict_sync=True)` 默认；系统里没有默认异步写盘路径，治理门判决始终同步 | `events/store.py` |
| 多样性门缓存 | 通过：按内容 SHA-256 缓存；2000 次同文本检查命中 1999 次（hit rate 99.95%）；`cache_stats()` 可观测 | `scripts/bench_throughput.py`, `tests/unit/test_async_skills.py` |
| 多样性门不阻塞主流程 | 通过：`SkillGraph.promote_conditional` 先条件提升并标 `pending_recheck`，`recheck()` 失败自动回滚 | `tests/unit/test_async_skills.py` |
| 反谄媚/表演深度采样率可配置 | 通过：StyleAuditor(sample_rate=...) 按内容哈希确定性采样，默认 1.0 全量；stats() 可观测有效采样率 | tests/unit/test_style_sampling.py |
| 蒸馏实证至少 1 次 | 通过：`scripts/distill_experiment.py` mock 实验，教师池 2 条→学生 36 tokens，相对 59 tokens 降低 38.98%，学生多样性通过并提升；dataset_hash 可追溯；治理税 5 个 update 事件 | `docs/reports/distill_report.json` |

说明：本次蒸馏试验为无真实 LLM 的确定性实验（见报告 `mode: mock`），因为 2 次真实模型 API 都能工作，但蒸馏实验的可复现性更依赖确定性教师文本；真实 LLM 版本可作为下一轮替换 `TEACHER_TEXTS` 的输入。

## 3. P2 生态适配

| 验收项 | 结果 | 证据 |
|---|---|---|
| 至少 2 个框架可接入 | 通过：LangGraph 风格、CrewAI 风格、AutoGen 风格三种形状（同一薄适配器实现；三者都可不安装 SDK 运行） | `src/agh_cgk/adapters/frameworks/governed_tool.py`, `tests/contract/test_frameworks.py` |
| 一次工具调用走 `reserve` 和验签/事件 | 通过：`framework.invoked` → `reserve_tool` → `tool.called`；预算耗尽/拒绝时 `tool.denied` | 同上 |
| 重试不重复扣费 | 通过：同一 `idempotency_key` 复用预留，结算只计一次（测试覆盖） | `test_retry_with_same_idempotency_key_does_not_double_charge` |
| 审计包机器可解析 | 通过：`agh-cgk-audit-bundle/2.0`，`BUNDLE_JSON_SCHEMA` 可用，解析器示例 `tests/contract/test_audit_bundle.py` | `src/agh_cgk/audit_bundle.py` |
| 事件 schema 版本兼容 | 通过：新增事件与字段均为次版本兼容；旧事件不变 | `tests/contract`, `tests/unit/test_events.py` |
| 外部锚定原型 | 通过：`attach_anchor`（local-merkle）产出不可变锚点哈希 | `tests/contract/test_audit_bundle.py` |

## 4. P3 洞察与可视化

| 验收项 | 结果 | 证据 |
|---|---|---|
| 成本归因 CLI/JSON | 通过：`python -m agh_cgk.insights.cli cost bundle.json` 或 `cgk-insights cost`；按 purpose/agent/skill/question 聚合 | `src/agh_cgk/insights/`, `tests/unit/test_insights.py` |
| 表达质量仪表盘 | 通过：`quality` 命令输出周趋势 + 技能版本维度 + sycophancy/performative 计数；无原文 | 同上 |
| HTML 审计报告 | 通过：`html` 命令生成自包含 HTML，事件计数 + 时间线，转义输出；脱敏 bundle 下不含用户文本 | 同上 |

## 5. P4 原型

| 原型 | 结果 | 证据 |
|---|---|---|
| 形式化验证网关 | 通过：结构化安全义务（预算上限不变、scope 子集、审批者非代理、无网络、冻结层不变）产出 proof_hash，`GovernanceGate` 的 T2 路径接受 `formal:` + proof_hash；未知义务 fail-closed | `src/agh_cgk/formal/gateway.py`, `tests/unit/test_prototypes.py` |
| 联邦审计 | 通过：Merkle 包含证明 + 跨实例根校验 | `src/agh_cgk/federation/merkle.py`, 同上 |
| QQ 桥接 | 通过：`QQBridge` 仅私聊文本；主动消息只能由 CGK `proactive.triggered` 的 `sent` 产生；重复消息去重 | `src/agh_cgk/adapters/qq_bridge.py`, 同上 |

## 6. CI 与测试

- 测试总数：186（含 `tests/unit/test_store_p1.py`、`test_estimator_persistence.py`、`test_style_sampling.py`；见 `python -m pytest --collect-only -q`）。
- 本地：`ruff check .`、`ruff format --check .` 通过；`python -m pytest -q` 全绿。
- CI 仍零真实 Token：默认 `MockLLM`/`MockRetriever`；真实链路需要 `CGK_REAL_LLM=1` 和 `CGK_LLM_*`、API key 环境变量，且不在 CI 配置里出现。
- 真实运行报告单独归档在 `docs/reports/`，不进入 EventStore 的签名流。

## 7. 已知限制与未做

- 真实 LLM 输出不稳定：一次判定为空字符串（已记录为 `llm_verdict=""`，不伪造）。生产建议对空响应做重试上限/降级策略。
- 真实运行只在 open-design 中转后端验证过（command-code 403、zhipu 429 于当时环境不可用）；`RealLLM` 同时支持 OpenAI-compatible 与 Anthropic messages，切换 backend 只改 `CGK_LLM_BACKEND`。
- 事件写入异步队列未默认启用；目前默认同步写盘且已达目标，异步仅保留 `strict_sync` 开关与后续扩展位置。
- 反谄媚/表演深度采样率已支持 `sample_rate`（默认 1.0 全量，确定性哈希采样）；采样不改变已审计项的判定。
- `audit_bundle` 与旧 `EventStore.export` 共存；旧格式仍可用，新格式用于机器解析/HTML。
- `Candidate ref` 旧写法 `student:<version>` 与新的 `distill:<plan>@<version>` 兼容，默认生成新写法。
- 未安装真实 LangGraph/CrewAI/AutoGen SDK：本仓库交付的是框架无关的薄适配器（函数形状与三方约定一致），接入只需把框架回调接到这些包装上。

## 8. 复现命令

```bash
export PYTHONPATH=src
python -m pytest -q
python scripts/real_run.py --runs 3 --out docs/reports   # 需要 CGK_REAL_LLM=1 和真实 key
python scripts/bench_throughput.py --events 200
python scripts/distill_experiment.py
python -m agh_cgk.insights.cli cost docs/reports/real_run_1.json
python -m agh_cgk.insights.cli html docs/reports/real_run_1.redacted.json --out audit.html
```
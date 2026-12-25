# AGH-CGK

> AGH-CGK is built on the governance contract of Gray2006/AGH. It is not a fork and does not modify AGH core.

AGH-CGK 是构建在 [Gray2006/AGH](https://github.com/Gray2006/AGH) 治理契约之上的 **AGI 受治理认知与学习底座**。
它保留 AGH 的预授权预算账本、出处签名、哈希链重放、Arena 仲裁、T0/T1/T2 治理门，
把「提问、检索、推理、记忆、技能提升、用户画像、主动触达、情感渲染」全部变成**可预授权、可验签、可重放、可回滚**的治理事件。

- AGH 主库：[Gray2006/AGH](https://github.com/Gray2006/AGH)
- 契约文档：[GOVERNANCE_CONTRACT.md](https://github.com/Gray2006/AGH/blob/main/GOVERNANCE_CONTRACT.md)
- 消费方契约说明：[GOVERNANCE_CONTRACT_CONSUMER.md](GOVERNANCE_CONTRACT_CONSUMER.md)
- 使用说明：[docs/usage.md](docs/usage.md)
- 验收报告：[docs/acceptance.md](docs/acceptance.md)
- 对话与情感表达示例：[docs/dialogue_emotion_examples.md](docs/dialogue_emotion_examples.md)
- 参考文献：[docs/references.md](docs/references.md)
- 版本说明：[docs/versioning.md](docs/versioning.md)

**定位明确**：AGH-CGK 不是训练框架、不是推理引擎替代品、不是 AGH 的 fork 衍生版；
QQ 只是渠道，不决定自主性；自主性来自问题账本、检索治理、推理程序、技能图谱和 UpdateLease。
所有测试零真实 Token 调用，外部模型/检索/QQ 全部可 mock。

## 快速开始（离线 mock）

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check src tests
python -m pytest -q
python examples/e2e_learning_loop.py
python examples/e2e_relation_layer.py
```

详细接口、逐模块步骤与错误处理见 [docs/usage.md](docs/usage.md)。

依赖锁定：`agh-gestalt` 指向 `Gray2006/AGH` 的固定 tag/commit，不依赖 PyPI 版本（见 `pyproject.toml`）。

## 目录结构

```
AGH-CGK/
  README.md
  GOVERNANCE_CONTRACT_CONSUMER.md
  pyproject.toml
  src/agh_cgk/
    events/          # 事件信封、schema、版本、幂等键、签名、重放
    ledger_adapter/  # 包装 AGH Ledger，purpose 预算标签与分用途上限
    questions/       # 问题账本、好奇心策略、状态机
    retrieval/       # 检索计划、预算预授权、证据签名
    memory/          # 带出处记忆、验签检索、Persona 子图
    reasoning/       # 神经符号推理程序、步级检查点、defer 路由
    skills/          # 技能图谱、候选、验证、提升、回滚、多样性门
    leases/          # UpdateLease 申请/结算/回滚点/TTL
    governance/      # T0/T1/T2 路由、Arena 假设仲裁适配
    global_ledger/   # 全局因果账本、聚合越界检测、协调令牌
    user_relation/   # Persona 接口、主动触达、情感渲染、反谄媚、隐私
    distill/         # 可选 EvoDRL 式教师池→学生适配器
    adapters/        # 唯一的 AGH 依赖隔离层 + mock LLM/检索器/QQ
    loop.py          # 自主自发学习闭环编排
  tests/ unit/ contract/ replay/ tamper/ budget/ governance/ e2e_mock/
  examples/
  docs/ architecture.md event_schema.md threat_model.md acceptance.md privacy_audit.md
```

## 不可违反的边界

1. 只依赖 AGH 公开契约；所有 `agh.*` import 隔离在 `adapters/agh_adapter.py`，契约测试兜底。
2. 所有外部动作先预授权：检索、记忆写入、推理原语、技能提升、适配器更新、主动触达、情感渲染、蒸馏提升，
   全部走 `Ledger.reserve/settle` 并以 `purpose:<purpose>:<principal>:<operation>` 标注用途。
3. 学习只允许更新：提示、工作流、阈值、技能、适配器；禁止权重、代码、安全边界、预算上限。
4. T0 低风险自动（且需复验）；T1 需验证或人工；T2 拒绝或正式验证/人工；AI 不能自批 T1/T2，不能自批预算追加。
5. 事件不可变、重复幂等键幂等、未知事件拒绝或降级记录、全部可 L1 重放（逐位一致）。
6. 审计对象是 **AI 行为与治理合规**，不是用户情感内容。用户情感释放无限制、无评判；
   危机升级、边界违规、自批更新、预算越界是不可关闭的硬审计。

## 里程碑

| 阶段 | 状态 | 交付 |
|---|---|---|
| M0 契约冻结 | 已上线 | AGH 主库 `GOVERNANCE_CONTRACT.md`（PR #1 已合并）；本仓库事件 schema 文档 |
| M1 好奇心与检索 MVP | 完成 | 事件信封、Ledger 适配、问题账本、检索预算、证据签名、记忆出处、mock 检索器 |
| M2 推理程序化 | 完成 | ReasoningProgram、步级检查点、defer 路由、Arena 假设仲裁适配 |
| M3 技能学习与回滚 | 完成 | SkillGraph、UpdateLease、replay/契约检查、多样性门、版本链与回滚 |
| M4 全局账本与端到端 | 完成 | 全局因果账本、聚合越界检测、端到端 mock 示例、验收报告 |
| M5 用户关系与增强 | 完成 | Persona 证据图、主动触达治理、情感渲染、反谄媚/表演深度审计、QQ 适配、蒸馏、隐私分级 |

详见 [docs/acceptance.md](docs/acceptance.md)。

## 下一阶段（P0–P4 优化与实战化）

| 阶段 | 目标 | 交付 | 验收 |
|---|---|---|---|
| P0 实跑基线 | 真实模型跑通端到端 | `adapters/llm_real/`（OpenAI-compatible 与 Anthropic messages，环境变量开关）、`ledger_adapter/estimator.py`、`retrieval/real_sources/`、真实实跑报告 | 3 次学习闭环 + 3 次用户关系闭环，真实 token 记录并校准；污染源拦截 100% |
| P1 预算与性能 | 治理层不成为瓶颈 | 吞吐基准、事件缓存/批量、多样性门缓存、异步复检回滚、蒸馏实证 | p50 吞吐 ≥ 目标、p99 < 目标；缓存命中可观测；蒸馏收益报告 |
| P2 生态适配 | 降低接入门槛 | `adapters/frameworks/`（LangGraph/CrewAI/AutoGen 形状）、`audit_bundle` 2.0 schema、解析器、锚定原型 | 至少 2 个框架形状可用；审计包可被外部解析 |
| P3 洞察与可视化 | 审计产物可操作 | `insights/`：成本归因、表达质量趋势、HTML 报告、CLI | 运营者可回答钱花在哪、表达是否在变好 |
| P4 长期探索 | 补齐治理深水区 | 形式化验证网关、Merkle 联邦审计、QQ 桥接原型 | 原型可演示，不阻塞主线 |

真实 LLM 默认关闭：CI 与本地测试使用 mock，不产生 token；真实运行命令与边界见 [docs/phase2_acceptance.md](docs/phase2_acceptance.md) 和 [docs/usage.md](docs/usage.md)。

`docs/reports/` 保留真实实跑报告、吞吐基准、蒸馏实验输出。

## v0.3.0（2026-12-25，论文/项目驱动迭代）

| 改进 | 依据 | 落地 |
|---|---|---|
| Conformal 预算区间 | Angelopoulos & Bates 2023 (arXiv:2107.07511) | `BudgetEstimator.conformal_interval / conformal_estimate` |
| RFC 6962 透明日志 | RFC 6962 | `federation/rfc6962.py`：包含证明 + 一致性证明 + 签名树头 |
| 间接 prompt injection 防护 | OWASP LLM01:2025; Greshake 2023; Instruction Hierarchy 2024; CaMeL | `retrieval/injection.py`，检索准入拒绝 + 未信任数据包装 |
| 租约能力衰减 | Macaroons (NDSS 2014); Biscuit | `leases/attenuate.py`，`UpdateLeaseManager.attenuate` 只减不增 |
| Distinct-n 多样性 | Li et al. 2016 (arXiv:1510.03055) | `DiversityGate` 新增 `distinct_n` 指标与阈值 |
| 签名密钥轮换 | — | `EventStore.rotate_signing_key`，旧事件仍可验签 |

版本号同步在 `pyproject.toml`、`src/agh_cgk/__init__.py`、`CHANGELOG.md`、`docs/versioning.md`，由 `tests/contract/test_version.py` 校验；
发布标签见 `v0.1.0` / `v0.2.0` / `v0.3.0` / `v0.3.1` / `v0.4.0` / `v0.4.1`。

## v0.4.1（2026-12-25，优化与去 AI 味）

- 学习闭环单一实现，去掉重复代码；
- `RelationLayer.express()` 本地表达链路，不额外调用 LLM、不额外消耗 Token；
- renderer 去 AI 写作腔（中英文常见套话）、新增更丰富情绪标签与可选共情开场；
- 版本规则：优化/修 bug 只更新 `z`。

## v0.4.0（2026-12-25，逻辑思维链路、情感模拟与拟人对话）

文献与落地（详见 [docs/references.md](docs/references.md)）：

| 方向 | 文献依据 | 落地 |
|---|---|---|
| 显式逻辑推理链 | CoT (Wei 2022)、Self-Consistency (Wang 2022)、Tree/Graph of Thoughts (Yao 2023; Besta 2023)、ReAct (Yao 2022)、Least-to-Most (Zhou 2022)、Step-by-Step Verification (Lightman 2023) | `reasoning/chain.py`：`ThoughtTree`、`StepVerifier`、`self_consistency`、`apply_rules`、`LeastToMost`、`react_trace` |
| 情感模拟与共情 | OCC 模型、Scherer CPM、ESConv (Liu 2021)、Empathetic Conversation (Rashkin 2019) | `user_relation/emotion.py`：`Appraisal` → 情绪标签 + `ExpressionPolicy`、`EmpathyPlanner`、`DialoguePlanner` |
| 拟人对话与表达质量 | PersonaChat (Zhang 2018)、BlenderBot (Roller 2020)、LaMDA (Thoppilan 2022)、Distinct-n (Li 2016)、Sycophancy (Sharma 2023) | `user_relation/style.py`：`HumanLikenessScorer`（distinct-n/长度/个性化/参与度/反谄媚惩罚） |
| 治理事件 | — | 新增 `emotion.appraised`、`dialogue.planned`；`RelationLayer.appraise_and_plan` 同时写事件 |

边界：推理只记录结构化节点/投票/哈希（不审计自由文本 CoT）；情感只输出表达策略，不评分用户情感；
拟人评分是 AI 输出质量的离线代理。

## v0.3.1（2026-12-25，优化与修 bug）

- 事件存储增量重放，append/验证不再每次全量 reduce；
- RealLLM 重试参数走环境变量（`CGK_LLM_MAX_RETRIES` / `CGK_LLM_RETRY_SLEEP`），purpose 在推理调用后恢复；
- 注入拒收写入 `prompt_injection.blocked` 事件；`EventStore.export` 输出审计包 v2 并带链头锚点；
- QQ 适配器拒绝非文本消息（`message_type`）；新增 `EventStore.rotate_file` 日志轮转；
- 版本规则：优化/修 bug 只动 `z`，`y` 保留，`x` 仅在重大突破时变更。

## License

MIT
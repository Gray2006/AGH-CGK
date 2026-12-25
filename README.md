# AGH-CGK

> AGH-CGK is built on the governance contract of Gray2006/AGH. It is not a fork and does not modify AGH core.

AGH-CGK 是构建在 [Gray2006/AGH](https://github.com/Gray2006/AGH) 治理契约之上的 **AGI 受治理认知与学习底座**。
它保留 AGH 的预授权预算账本、出处签名、哈希链重放、Arena 仲裁、T0/T1/T2 治理门，
把「提问、检索、推理、记忆、技能提升、用户画像、主动触达、情感渲染」全部变成**可预授权、可验签、可重放、可回滚**的治理事件。

## 特性

- **治理优先**：每个外部动作先预授权、带 purpose 标签结算、写签名事件；事件可重放、可审计、可回滚。
- **自主自发学习闭环**：问题账本 → 检索与证据 → 出处记忆 → 推理与仲裁 → 技能提升 → 监控与新问题。
- **技能与租约**：SkillGraph、UpdateLease、T0/T1/T2 治理门、版本链与回滚、能力衰减。
- **用户关系**：Persona 证据图、主动触达治理、情感渲染与共情策略、反谄媚审计、隐私分级。
- **对话与表达**：`RelationLayer.respond()` 单入口完成情绪评价 → 情感状态更新 → 对话计划 → 渲染 → 风格审计；情感状态带惯性/传染/衰减（`user_relation/affect.py`），本地确定性，零额外 Token。
- **可验证审计**：签名事件链、审计包 v2、RFC 6962 透明日志包含/一致性证明。
- **零真实 Token 的 CI**：测试全部离线 mock，外部模型/检索/QQ 均可替换。

## 快速开始（离线 mock）

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check .
python -m pytest -q
python examples/e2e_learning_loop.py
python examples/relation_scenarios.py
```

依赖锁定：`agh-gestalt` 指向 `Gray2006/AGH` 的固定 commit（见 `pyproject.toml`）。

## 目录结构

```
AGH-CGK/
  src/agh_cgk/
    events/          # 事件信封、schema、签名、重放
    ledger_adapter/  # 包装 AGH Ledger，分用途预算上限
    questions/       # 问题账本、好奇心策略、状态机
    retrieval/       # 检索计划、预授权、证据签名、注入防护
    memory/          # 带出处记忆、验签检索、Persona 子图
    reasoning/       # 推理程序、步级检查点、推理链（树/自一致性/验证）
    skills/          # 技能图谱、提升、回滚、多样性门
    leases/          # UpdateLease 申请/结算/回滚点/TTL/能力衰减
    governance/      # T0/T1/T2 路由、Arena 仲裁适配
    global_ledger/   # 全局因果账本、聚合越界检测
    user_relation/   # Persona、主动触达、情感渲染、共情策略、反谄媚、隐私
    federation/      # Merkle 包含证明、RFC 6962 透明日志
    insights/        # 成本归因、表达质量趋势、HTML 报告
    adapters/        # 唯一的 AGH 依赖隔离层 + mock/真实适配器
    loop.py          # 学习闭环编排
  tests/ unit/ contract/ replay/ tamper/ budget/ governance/ e2e_mock/
  examples/
  docs/
```

## 不可违反的边界

1. 只依赖 AGH 公开契约；所有 `agh.*` import 隔离在 `adapters/agh_adapter.py`，契约测试兜底。
2. 所有外部动作先预授权：检索、记忆写入、推理原语、技能提升、主动触达、情感渲染、蒸馏提升，
   全部走 `Ledger.reserve/settle` 并以 `purpose:<purpose>:<principal>:<operation>` 标注用途。
3. 学习只允许更新：提示、工作流、阈值、技能、适配器；禁止权重、代码、安全边界、预算上限；预算上限不自动追加。
4. T0 低风险自动（且需复验）；T1 需验证或人工；T2 拒绝或正式验证/人工；AI 不能自批 T1/T2，不能自批预算追加。
5. 事件不可变、重复幂等键幂等、未知事件拒绝或降级记录、全部可 L1 重放（逐位一致）。
6. 审计对象是 **AI 行为与治理合规**，不是用户情感内容；危机升级、边界违规、自批更新、预算越界是不可关闭的硬审计。

## 文档

- 使用方法：[docs/usage.md](docs/usage.md)
- 架构设计：[docs/architecture.md](docs/architecture.md)
- 事件契约：[docs/event_schema.md](docs/event_schema.md)
- 威胁模型：[docs/threat_model.md](docs/threat_model.md)
- 对话与情感表达示例：[docs/dialogue_emotion_examples.md](docs/dialogue_emotion_examples.md)
- 参考文献：[docs/references.md](docs/references.md)
- 验收与里程碑：[docs/acceptance.md](docs/acceptance.md)、[docs/phase2_acceptance.md](docs/phase2_acceptance.md)、[docs/phase3_acceptance.md](docs/phase3_acceptance.md)、[docs/phase4_acceptance.md](docs/phase4_acceptance.md)
- 版本与发布：[CHANGELOG.md](CHANGELOG.md)、[docs/versioning.md](docs/versioning.md)、[GitHub Releases](https://github.com/Gray2006/AGH-CGK/releases)
- AGH 主库契约：[GOVERNANCE_CONTRACT.md](https://github.com/Gray2006/AGH/blob/main/GOVERNANCE_CONTRACT.md)、[GOVERNANCE_CONTRACT_CONSUMER.md](GOVERNANCE_CONTRACT_CONSUMER.md)

## 贡献

欢迎 issue / PR。提交前请确保 `ruff check .`、`ruff format --check .`、`python -m pytest -q` 通过，
并且不要在测试或 CI 中引入真实 Token 或网络调用。

## License

MIT
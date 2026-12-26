<div align="center">

# AGH-CGK

**受治理的 AGI 认知与学习底座** —— 建模、推理、检索、记忆、技能提升都在 AGH 治理契约下变成可预授权、可验签、可重放、可回滚的事件。

[![CI](https://github.com/Gray2006/AGH-CGK/actions/workflows/ci.yml/badge.svg)](https://github.com/Gray2006/AGH-CGK/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-%3E%3D3.11-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.8.0-orange)](https://github.com/Gray2006/AGH-CGK/releases)
[![Tests](https://img.shields.io/badge/tests-314%20passing-brightgreen)](https://github.com/Gray2006/AGH-CGK/actions/workflows/ci.yml)

</div>

AGH-CGK 是构建在 [Gray2006/AGH](https://github.com/Gray2006/AGH) 治理契约之上的 **AGI 受治理认知与学习底座**。
它不修改 AGH 核心、不是 fork，只依赖 AGH 公开契约。（AGH-CGK is built on the governance contract of Gray2006/AGH. It is not a fork and does not modify AGH core.）

> [!NOTE]
> 只需最小治理内核？直接用 AGH。想要「好奇心求知 + 技能学习 + 用户关系 + 可审计对话」整套闭环，用 AGH-CGK。

## 为什么需要它

自主智能体真正缺的不是更强的模型，而是**可审计的行为边界**：
花多少预算、改了什么技能、为什么主动联系用户、情绪表达是否越界，都应当有签名事件可查、可重放、可回滚。
AGH-CGK 把这一切做成治理原语，而不是事后日志。

## 核心特性

- **治理优先**：每个外部动作先预授权、按 purpose 结算、写签名事件；可重放、可审计、可回滚。
- **自主自发学习闭环**：问题账本 → 检索与证据 → 出处记忆 → 推理与仲裁 → 技能提升 → 监控与新问题。
- **技能与租约**：SkillGraph、UpdateLease、T0/T1/T2 治理门、版本链与回滚、能力衰减。
- **用户关系与表达**：Persona 证据图、主动触达治理、情感动力学（PAD 连续状态 + 惯性/传染/衰减）、反谄媚审计、隐私分级。
- **对话单入口**：`RelationLayer.respond()` 一次完成 情绪评价 → 状态更新 → 计划 → 口语化渲染 → 质量自查与风格审计；`feedback()` 按用户反馈调措辞权重，`converse()` 从用户话里吸收短表达并组合新开场，`curious_lookup()` 对不懂的情绪词按治理流程查询入库；本地确定性、零额外 Token。
- **可验证审计**：签名事件链、审计包 v2、RFC 6962 透明日志包含/一致性证明。
- **零真实 Token 的 CI**：314 项测试全部离线 mock，外部模型/检索/QQ 均可替换。

## 架构一览

```
                    ┌─────────────────────────────────────────┐
                    │             AGH 治理契约                │
                    │  预算账本 · 出处签名 · T0/T1/T2 · Arena  │
                    └───────────────────┬─────────────────────┘
                                        │ 仅在 adapters/agh_adapter.py 隔离
┌───────────────────────────────────────┴───────────────────────────────────────┐
│                               AGH-CGK 认知层                                  │
│                                                                               │
│  问题账本 ──▶ 检索/证据 ──▶ 出处记忆 ──▶ 推理链 ──▶ Arena ──▶ 技能图谱/租约  │
│       ▲                                                │                      │
│       └──────────── 监控/新问题 ◀── 回滚/多样性门 ◀────┘                      │
│                                                                               │
│  用户关系：Persona · 主动触达 · 情感动力学 · 对话计划 · 风格审计              │
│  审计：事件链 · 重放 · 审计包 v2 · RFC 6962 透明日志 · 成本洞察               │
└───────────────────────────────────────────────────────────────────────────────┘
```

## 快速开始

```bash
git clone https://github.com/Gray2006/AGH-CGK.git
cd AGH-CGK
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

python -m pytest -q                 # 314 项测试，零真实 Token
python examples/e2e_learning_loop.py   # 学习闭环离线演示
python examples/relation_scenarios.py  # 中文对话 + 情感动力学场景
```

一行调用对话表达（不消耗额外 Token）：

```python
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import Appraisal

relation = RelationLayer(CGKContext(clock=FakeClock()))
out = relation.respond(
    semantic_content="构建在 test_parse_empty_input 失败，空列表时返回了 None。",
    appraisal=Appraisal(goal_congruence=0.15, agency="circumstance", controllability=0.2, certainty=0.8),
)
print(out["emotion_label"], out["text"])
# sadness 这确实不好受。 构建在 test_parse_empty_input 失败，空列表时返回了 None。
```

依赖锁定：`agh-gestalt` 指向 `Gray2006/AGH` 固定 commit（见 `pyproject.toml`），不跟 PyPI 浮版本。

## 实际效果：多轮对话的情感状态

同一句坏消息连说三轮，情绪不是一句固定套话：

| 回合 | 情绪 | valence | 输出 |
|---|---|---|---|
| 1 | concerned | -0.72 | 听着就沉。 构建又挂了。 |
| 2 | concerned | -0.75 | 这确实不好受。 构建又挂了。 |
| 3 | concerned | -0.75 | 换我也有点顶不住。 构建又挂了。 |
| 4 | joy | 0.36 | 终于全绿了。 |

情感状态（PAD：valence/arousal/dominance）带惯性、用户情绪传染、向基线衰减与有界种子漂移，
每回合写签名事件 `emotion.state`。详见 [对话与情感表达示例](docs/dialogue_emotion_examples.md)。

## 不可违反的边界

1. 只依赖 AGH 公开契约；所有 `agh.*` import 隔离在 `adapters/agh_adapter.py`，契约测试兜底。
2. 所有外部动作先预授权：检索、记忆写入、推理原语、技能提升、主动触达、情感渲染、蒸馏提升，
   全部走 `Ledger.reserve/settle` 并以 `purpose:<purpose>:<principal>:<operation>` 标注用途。
3. 学习只允许更新：提示、工作流、阈值、技能、适配器；禁止权重、代码、安全边界、预算上限；预算上限不自动追加。
4. T0 低风险自动（且需复验）；T1 需验证或人工；T2 拒绝或正式验证/人工；AI 不能自批 T1/T2，不能自批预算追加。
5. 事件不可变、幂等键幂等、未知事件拒绝或降级记录、全部可 L1 重放（逐位一致）。
6. 审计对象是 **AI 行为与治理合规**，不是用户情感内容；危机升级、边界违规、自批更新、预算越界是不可关闭的硬审计。

## 目录结构

```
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
  user_relation/   # Persona、主动触达、情感动力学、渲染、反谄媚、隐私
  federation/      # Merkle 包含证明、RFC 6962 透明日志
  insights/        # 成本归因、表达质量趋势、HTML 报告
  adapters/        # 唯一的 AGH 依赖隔离层 + mock/真实适配器
  loop.py          # 学习闭环编排
tests/             # unit / contract / replay / tamper / budget / governance / e2e_mock
examples/          # 可离线运行的端到端示例
docs/              # 架构、事件契约、威胁模型、验收、文献、示例
```

## 文档

| 想了解 | 看这里 |
|---|---|
| 上手与接口 | [docs/usage.md](docs/usage.md) |
| 架构设计 | [docs/architecture.md](docs/architecture.md) |
| 事件契约 | [docs/event_schema.md](docs/event_schema.md) |
| 威胁模型 | [docs/threat_model.md](docs/threat_model.md) |
| 对话与情感表达 | [docs/dialogue_emotion_examples.md](docs/dialogue_emotion_examples.md) |
| 参考文献 | [docs/references.md](docs/references.md) |
| 验收与里程碑 | [docs/acceptance.md](docs/acceptance.md) · [phase2](docs/phase2_acceptance.md) · [phase3](docs/phase3_acceptance.md) · [phase4](docs/phase4_acceptance.md) |
| 版本与发布 | [CHANGELOG.md](CHANGELOG.md) · [docs/versioning.md](docs/versioning.md) · [Releases](https://github.com/Gray2006/AGH-CGK/releases) |
| 上游 AGH 契约 | [GOVERNANCE_CONTRACT.md](https://github.com/Gray2006/AGH/blob/main/GOVERNANCE_CONTRACT.md) · [CONSUMER](GOVERNANCE_CONTRACT_CONSUMER.md) |

## 贡献

欢迎 issue / PR。提交前确保 `ruff check .`、`ruff format --check .`、`python -m pytest -q` 通过，
并且不要在测试或 CI 中引入真实 Token 或网络调用。

## License

[MIT](LICENSE)
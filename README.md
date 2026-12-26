<div align="center">

# AGH-CGK · v0.13.0

**让 AI 智能体从反馈中学习，让每次技能更新都有据可查、可以回滚。**

A Python framework for AI agents that learn from feedback, track evidence, and roll back skill updates.

[![CI](https://github.com/Gray2006/AGH-CGK/actions/workflows/ci.yml/badge.svg)](https://github.com/Gray2006/AGH-CGK/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)](pyproject.toml)
[![MIT License](https://img.shields.io/badge/License-MIT-16856A)](LICENSE)

[快速开始](#快速开始) · [对话与反馈](#对话与反馈) · [技能如何更新](#技能如何更新) · [自适应对话](docs/adaptive_dialogue.md) · [接入指南](docs/usage.md) · [更新记录](CHANGELOG.md)

</div>

AGH-CGK 是一个面向智能体开发者的 Python 库。它把**对话偏好、知识检索、技能版本和审计记录**接到同一个会话里。你可以沿用现有模型和工具，逐步接入需要的能力。

**开发指南** · [后台自主学习与跨进程恢复](docs/background.md) · [本地 Qwen 多轮实测](docs/model-evaluation.md) · [长对话连续性回归](docs/dialogue-continuity.md) · [情绪表达与反馈学习](docs/emotional-expression.md)

## v0.13.0：情境驱动的主动对话

在用户明确授权的情况下，CGK 可以**不等用户主动开口**，结合有限近期事件记忆、未完话题、公开动态和内部功能性好奇／积极任务评价，自主选择是否生成一条可忽略的聊天邀请。

- 记得明确提过的面试、考试、学习计划、项目或其他安全公开主题，在合适时间主动跟进；支持宿主自定义有限事件分类和已确认的公开更新。
- 研究遇到知识缺口或取得进展时，计算状态可单独形成主动讨论动机，不要求先产生已验证的研究成果，更不将用户沉默当作负面情绪。
- 先本地筛选触发、时机、许可、频率；未选中不调用模型，每个选中动作最多一次生成。草稿不合格就不发送。所有主动发送仍由宿主适配器实现。
- 事件数据有上限、有过期、有撤回。用户不愿再聊某个话题或关闭主动联系时停止；保留原 v0.12.0 接入接口和状态迁移路径。

[情境主动对话接入与真实模型样例](docs/contextual-initiative.md)

## DeepSeek 对接

官方 DeepSeek 兼容配置使用 `deepseek-flash`，日常对话默认关闭思考，复杂任务可显式开启；云端使用宿主安全配置的 `DEEPSEEK_API_KEY`。本地蒸馏模型真实测试与官方 API 协议回归分开报告，请见 [DeepSeek 实验报告](docs/deepseek-evaluation.md)。

## v0.12.0：向 AGI 认知架构推进

不再只有用户提问才发生认知活动。新增可选 `CognitiveKernel`，将感知、内在动机、评价、动作选择、证据核验、技能迭代与反馈连成持久循环。

- **内在好奇**：在宿主授权的公开主题和先修关系内自主选择知识缺口，失败退避、按日预算，应用独立验收标准。
- **功能性情感**：自主研究中的不确定、进展与受阻驱动内部评价状态，闲置时自然衰减，不把用户沉默解释为拒绝。
- **主动交流**：默认关闭；授权后可生成自然、可忽略的聊天邀请，通过宿主提供的发送适配器交付。静默时段、冷却、每日上限、撤回和跨进程防重保障用户控制。
- **轻量化**：保留原有接口和数据；紧凑提示、零模型精确复述、局部记忆和评估、可控重写预算；技能快照缓存避免重复解析，保留隔离和完整性检查。新模块没有新增强制依赖。

[认知架构及论文映射](docs/cognitive-architecture.md) · [实测、Token 与性能报告](docs/autonomy-evaluation.md) · [后台示例](examples/autonomous_agent.py)

CGK 是**面向 AGI 的实验性认知架构**，不是已达到 AGI 的系统。内部情感是计算状态，不代表意识或主观感受。

## v0.11.0 新功能

- **长期情感记忆**：只保留有限场景下明确自述的情绪类别和历史变化，跨会话恢复；不会把历史心情当作当前感受，可关闭或清除。
- **个性化表达学习**：记住分场景的偏好，例如焦虑时先倾听、喜悦时自然回应；从明确反馈调整风格，不把重复出现当作喜欢。
- **语义级重复检测**：默认检测短句中的相近表达意图，可选本地中文向量模型；检测到相似草稿时最多尝试一次预算受控的改写，并记录仍未解决的重复。保护数字、日期、明确原样输出等事实敏感内容。
- **自主效果评估**：滚动观察草稿问题、最终警告、重复、降级和用户明确反馈，按策略汇总；失败信号降低相关策略权重，不把启发式评分当作真实用户满意度。

[接入说明、真实模型对照、完整对话样例和限制](docs/long-term-dialogue.md)

## v0.10.1 优化

对话会根据上一轮和当前感受调整语气。反复出现的表达问题会影响同类场景的下一次提示，改善后逐渐减弱。后台技能因规则变更失效后，可用新证据重新验证并生成独立版本。详见[实测结果与限制](docs/emotional-expression.md)。

## 使用场景

| 场景 | 系统的处理方式 |
| --- | --- |
| “我准备了很久，没通过面试，很失落。” | 从具体处境、表达空间、努力角度选择情绪表达策略，不机械劝人振作。 |
| “以后说话别那么直白，温柔一点。” | 记住情绪表达偏好，并从用户对实际回复的反馈调整场景级表达策略。 |
| “我把又怕又期待的状态叫作小风筝。” | 在治理预算内保存组合词义，跨会话可回忆、更新、撤销。 |
| 后台资料或独立验收标准变化 | 按期核验；活动技能不满足验收时暂停引用，跨进程保留状态。 |
| “刚才我只想吐槽，但现在帮我想想怎么办。” | 结合转折后的请求，切换到解决问题的策略。 |
| “以后不要太简短，详细解释一下。” | 记住偏好。改成“这次”时只影响当前回复。 |
| “上次资料错了，请重新查一下粒子模型。” | 移除旧参考并尝试重新查阅，遇到相互矛盾的释义时暂缓采纳。 |
| 学过队列知识后再问队列问题 | 已启用的相关技能会作为参考传入模型，返回引用的技能版本。 |
| 一个技能连续三次未通过宿主评估 | 自动回到前一版本。没有可用前版时暂停引用。 |

[学习与回滚接入指南](docs/learning_v09.md) · [可运行的学习示例](examples/learn_and_apply.py) · [对话行为测试](tests/unit/test_agh_cgk_review.py)

| 想解决的问题 | 从这里开始 |
| --- | --- |
| 怎样让助手记住沟通偏好？ | 用 [RelationLayer](src/agh_cgk/relation.py) 处理对话、接收反馈、保存个人状态。 |
| 一条新知识从哪里来？ | 用 [LearningLoop](src/agh_cgk/loop.py) 记录问题、检索来源和证据，再把通过检查的结果写入记忆。 |
| 智能体能改什么、花多少？ | 用 [预算账本](src/agh_cgk/ledger_adapter/) 分配额度，用 [更新租约](src/agh_cgk/leases/) 限定变更对象、范围和有效期。 |
| 怎样复查一次更新？ | 用 [事件存储](src/agh_cgk/events/store.py) 验签、重放并比对状态摘要，用 [技能图谱](src/agh_cgk/skills/) 回滚版本。 |

## 快速开始

需要 Python 3.11 及以上版本和 Git。已下载源码可跳过前两行。首次安装会下载依赖，包括 [项目锁定的 AGH 提交](pyproject.toml)。安装完成后，下面的演示可以离线运行，无需模型密钥。

```bash
git clone https://github.com/Gray2006/AGH-CGK.git
cd AGH-CGK
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python examples/e2e_learning_loop.py
python examples/learn_and_apply.py
python examples/adaptive_chat.py
```

Windows PowerShell 请用 `.\.venv\Scripts\Activate.ps1` 激活虚拟环境。

**第一个演示的两行关键输出** [离线演示](examples/e2e_learning_loop.py) 用“天空为什么是蓝色的？”作为样例，比较两种预设解释，依次启用两个技能版本，再主动回滚一次。

```text
promoted: True rolled_back_version: 1.0.0
replay check mismatches: []
```

第一行表示技能已启用并回到 `1.0.0`。第二行的空列表表示重放得到的状态摘要与记录一致。你可以用这个例子验证自己的环境，再替换检索器或模型。

第二个演示将两份本地样本中的 FIFO 规则交给学习流程。看到 `skill:queue@v-q-001` 表示已启用的版本进入了模型的参考资料。第三个演示展示中文对话、查词和撤销偏好。示例使用固定的模型返回，接入真实模型前请按[指南](docs/adaptive_dialogue.md)配置预算。

## 对话与反馈

已有模型或应用负责生成答案时，把回答草稿传给 `converse()`。下面的示例会去掉草稿开头的“需要注意的是”和结尾的客套话，再记录用户对回复长度的反馈。

```python
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer

ctx = CGKContext()
chat = RelationLayer(ctx)

reply = chat.converse(
    user_message="构建为什么失败？",
    reply_text="需要注意的是，解析器遇到空列表时返回了 None，导致测试失败。希望这能帮到你！",
    style="short",
)
print(reply["text"])
# 解析器遇到空列表时返回了 None，导致测试失败。

feedback = chat.feedback(reply["response_id"], "corrected", note="以后尽量简短点")
print(feedback["profile"]["verbosity"])  # 0.42，初始值为 0.50
assert ctx.store.verify()
assert ctx.store.check_recorded_digests() == []
```

`verbosity` 越低，后续回复越倾向于简短。跨进程保留偏好时，调用 `chat.persist_state(path)`，下次用 `chat.load_state(path)` 恢复。每位用户应有独立的会话和状态文件。

### 一段对话里，助手学到了什么？

运行 `python examples/adaptive_chat.py`。演示使用预设的模型草稿，程序实际执行语境判断、资料查阅、偏好更新和撤销。

| 用户说 | 程序如何处理 |
| --- | --- |
| 我说的「没电」就是好累。 | 记下这个用户对“没电”的个人用法。 |
| 今天又没电了，只想说两句。 | 结合上文选择倾听，去掉草稿中的客套和例行反问，留下“你说，我听着。” |
| 我分不清自己是委屈还是难过。 | 生成内部问题“「情绪颗粒度」通常指什么？”，从本地词典取得释义，供本轮模型参考。 |
| 以后直接点，别总反问我。 | 更新表达偏好。调用 `chat.rollback_learning()` 可撤销最近一次偏好更新。 |

自动查阅由新消息触发，每轮最多查一个词。模型草稿重复时，系统最多额外调用一次模型尝试改写。可用 `learn_unknown=False` 和 `retry_repetition=False` 分别关闭这两项行为。

[自适应对话指南](docs/adaptive_dialogue.md) 介绍了真实模型配置、查阅范围、个人状态保存和最近五次偏好更新的回退方法。

## 技能如何更新

[AGH](https://github.com/Gray2006/AGH) 提供账本、签名、事件日志和治理状态机。AGH-CGK 通过[公开契约适配层](src/agh_cgk/adapters/agh_adapter.py) 使用这些能力，负责编排从问题到技能更新的过程。

AGH-CGK uses the public AGH contract. It is not a fork and does not modify AGH core.

```mermaid
flowchart TD
    Q["登记问题与探索预算"] --> B{"额度足够？"}
    B -->|否| Stop["停止检索并记录原因"]
    B -->|是| E["检索并核验来源"]
    E --> D{"证据支持唯一结论？"}
    D -->|否| Follow["登记待核实问题"]
    D -->|是| M["写入带出处的记忆"]
    M --> H["按需提出技能候选"]
    H --> G{"验证与授权通过？"}
    G -->|否| Keep["保留当前版本"]
    G -->|是| V["在租约内启用新版本"]
    V --> R["相关对话引用技能，宿主评估结果"]
    R -->|连续三次失败| Back["回滚或暂停引用"]
```

**更新权限按风险分级。** T0 低风险变更可自动执行并复验。T1 需要通过验证或人工批准。T2 需要人工批准或满足形式化验证要求。智能体不能自行批准自己的更新或追加预算。

这里的学习发生在应用层，涉及提示、工作流、阈值、技能和适配器。框架不会自行训练模型权重或改写项目源码。签名和重放能帮助核对记录，来源本身是否可信仍需结合业务判断。

## 接入现有项目

- **接入模型**　将模型适配器传给 `CGKContext(llm=...)`，调用 `converse(user_message=...)` 时省略 `reply_text`。项目提供 [OpenAI 兼容接口和 Anthropic Messages 适配器](src/agh_cgk/adapters/llm_real/)，可查看[配置项](src/agh_cgk/adapters/llm_real/config.py)。
- **接入知识源**　先用[本地 JSONL 语料](src/agh_cgk/retrieval/real_sources/sources.py)测试检索。需要外部词义时，再显式配置[联网查阅](src/agh_cgk/retrieval/real_sources/web_lookup.py)。
- **接入工具**　用 [GovernedTool](src/agh_cgk/adapters/frameworks/) 包装已有 Python 函数，再接入 LangGraph、CrewAI 或 AutoGen 风格的工作流。

> [!IMPORTANT]
> 默认配置使用内存事件存储和演示签名密钥。部署前请配置独立密钥、持久化存储和预算，并限制个人状态文件的访问权限。启用外部模型或联网检索后，调用可能产生费用，数据也可能发送给服务提供方。

## 示例与文档

| 任务 | 可运行示例 | 进一步阅读 |
| --- | --- | --- |
| 观察多轮语气变化 | [relation_scenarios.py](examples/relation_scenarios.py) | [对话与情感表达](docs/dialogue_emotion_examples.md) |
| 检查探索预算耗尽时的行为 | [budget_refusal.py](examples/budget_refusal.py) | [架构与数据流](docs/architecture.md) |
| 比较完整与脱敏的审计包 | [audit_bundle.py](examples/audit_bundle.py) | [事件契约](docs/event_schema.md) · [隐私分级](docs/privacy_audit.md) |
| 了解用户画像与主动触达 | [e2e_relation_layer.py](examples/e2e_relation_layer.py) | [威胁模型](docs/threat_model.md) |

更多资料见 [AGH 契约说明](GOVERNANCE_CONTRACT_CONSUMER.md)、[参考文献](docs/references.md)、[版本说明](docs/versioning.md) 和 [Releases](https://github.com/Gray2006/AGH-CGK/releases)。

验收记录涵盖[基础能力](docs/acceptance.md)、[第二阶段](docs/phase2_acceptance.md)、[第三阶段](docs/phase3_acceptance.md)和[第四阶段](docs/phase4_acceptance.md)。

## 参与贡献

欢迎提交 [Issue](https://github.com/Gray2006/AGH-CGK/issues) 或 Pull Request。修复对话问题时，请附上脱敏的输入、实际回复和预期行为。测试使用离线数据和模拟适配器，提交前运行以下检查。

```bash
python -m ruff check .
python -m ruff format --check .
python -m pytest -q
```

本项目采用 [MIT 许可证](LICENSE)。

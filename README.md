<div align="center">

# <img src="assets/brand/cgk-refined-icon.png" width="24" height="24" alt="" /> AGH-CGK

**让 AI 智能体学会持续学习、自然表达、主动探索与可验证的自我迭代。**

A lightweight Python cognitive framework for adaptive dialogue, autonomous learning, proactive interaction, and verifiable skill evolution.

<sub>认知演化核 · Understand. Learn. Evolve.</sub>

[![CGK Cognition](assets/brand/cgk-badge.svg)](docs/cognitive-architecture.md)
[![Latest stable](https://img.shields.io/github/v/release/Gray2006/AGH-CGK)](https://github.com/Gray2006/AGH-CGK/releases/latest)
[![2.0 Alpha Preview](https://img.shields.io/badge/Preview-2.0.0--alpha.1-137C79)](https://github.com/Gray2006/AGH-CGK/releases/tag/v2.0.0-alpha.1)
[![CI](https://github.com/Gray2006/AGH-CGK/actions/workflows/ci.yml/badge.svg)](https://github.com/Gray2006/AGH-CGK/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)](pyproject.toml)
[![MIT License](https://img.shields.io/badge/License-MIT-16856A)](LICENSE)

[零基础使用指南](docs/beginner-guide.md) · [核心能力](#核心能力) · [快速开始](#快速开始) · [对话与反馈](#对话与反馈) · [技能如何更新](#技能如何更新) · [自适应对话](docs/adaptive_dialogue.md) · [接入指南](docs/usage.md) · [更新记录](CHANGELOG.md) · [稳定版](https://github.com/Gray2006/AGH-CGK/releases/latest) · [2.0 预览版](https://github.com/Gray2006/AGH-CGK/releases/tag/v2.0.0-alpha.1)

</div>

> [!NOTE]
> **CGK 2.0 下一代认知架构 · 独立预览版已开放**
>
> 新增资源动态调度中心、情境记忆与个人词义演化、共享证据与 AGH 多视角协同、可验证的任务经验迭代，以及可选 Rust 调度内核。模块按需加载，预算与权限保持可控。
>
> [下载 v2.0.0-alpha.1](https://github.com/Gray2006/AGH-CGK/releases/tag/v2.0.0-alpha.1) · [预览版源码](https://github.com/Gray2006/AGH-CGK/tree/v2.0.0-alpha.1) · [新架构与体验指南](https://github.com/Gray2006/AGH-CGK/blob/v2.0.0-alpha.1/docs/nextgen-preview.md)
>
> 预览版通过 Linux、Windows 和两版 DSH 兼容验收；开放语义、自然表达及长期学习效果仍待进一步验证。建议独立安装，保留正式 v1.4.0 稳定版和原数据。

**CGK（认知演化核）让已有 AI 从一次性的回答，转向可积累、可验证、可更新的经验。**  
它是可嵌入的轻量 Python 认知内核，不替换模型，也不限于聊天。

> **理解语境 → 发现缺口 → 学习与实验 → 独立验证 → 应用经验 → 监测与回退**

[零基础 AI 接入指南（无需自己编程）](docs/beginner-guide.md) · [通用任务演示](docs/beginner-guide.md#cgk-guide-tasks) · [技术接入](docs/usage.md)

## 核心能力

**与仅保存聊天记录或追加提示词的方案不同，CGK 将记忆、主动探索、任务学习和安全迭代组成同一个受治理的闭环。**

### 认知与决策链路（2.0 预览架构）

```mermaid
flowchart TD
    U["用户输入 · 环境事件 · 任务目标"] --> C["语境理解与任务分类"]
    C --> W["共享认知空间 · 匹配已有证据"]
    M["长期记忆 · 个人词义 · 情感变化"] <-->|按需读写| W
    F["事实 · 来源 · 历史经验"] <-->|按时间与范围核对| W
    W --> S["资源动态调度中心<br/>质量优先 · 预算 · 容量 · 时间"]
    S --> L0["本地精确处理<br/>无需模型"]
    S --> L1["单模型处理<br/>压缩必要上下文"]
    S --> L2["补充证据与复核<br/>仅处理缺口"]
    S --> L3["AGH 多视角协同<br/>复杂任务按需启用"]
    L0 --> V["结果检查与证据核对"]
    L1 --> V
    L2 --> V
    L3 --> V
    V -->|符合要求| O["自然表达 · 任务结果 · 主动交流建议"]
    V -->|不足或冲突| S
    V -->|超出权限或预算| X["暂停 · 澄清 · 等待"]
    O --> E["经验记录与反馈"]
    E --> H["能力缺口 · 候选改进 · 独立验证"]
    H -->|通过且获准| W
    H -->|未通过| R["保留旧策略 · 回退"]
    classDef core fill:#0D4750,stroke:#62C9BF,color:#FFFFFF,stroke-width:2px;
    classDef route fill:#E5F4F1,stroke:#238C82,color:#153C3E;
    classDef memory fill:#F5EBD2,stroke:#AD8B43,color:#503B17;
    classDef stop fill:#F3E7E5,stroke:#A36B66,color:#603A36;
    class W,S,V core;
    class L0,L1,L2,L3 route;
    class M,F,E,H memory;
    class X,R stop;
```

图中是宿主可组合的认知、调度及学习流程，不是模型的内部思考文字。预览版新模块需显式接入；四类处理路径按证据和预算选择，未验证的学习候选不会自动替换稳定策略。


- **长期记忆与动态情绪表达**：保存经许可的个人偏好、事实及情绪变化，按具体语境调整沟通方式，并允许纠正、撤销。[记忆与风格](docs/durable-memory-style.md)
- **自主好奇与知识演化**：在授权主题和预算内发现知识缺口、查阅并核对来源；带出处和时间的事实可区分旧记录与新版本。[后台学习](docs/background.md) · [事实演化](docs/cognition-v11.md)
- **通用任务学习与跨任务迁移**：记录真实操作结果和失败经验，组合候选策略，用新样本复核后再选择是否采用；不限于情感对话。[通用任务](docs/general-tasks.md)
- **可验证的自我迭代**：候选经过证据、独立验收及治理门，保留技能版本、签名事件和回滚点；表现退化则暂停或回退。[认知架构](docs/cognitive-architecture.md) · [策略验收](docs/policy-trial.md)
- **受控主动交流**：根据近期事件、未完话题及功能性内部动机决定是否提议开启话题，遵守许可、静默时段与频率限制；消息由宿主发送。[主动交流](docs/contextual-initiative.md) · [跨会话实测](docs/longitudinal-outreach.md)
- **轻量化、不绑定模型**：本地执行精确回忆、筛选、预算与验证等可确定任务，按需调用 GPT、DeepSeek 等兼容模型；不强制每轮多次推理。[模型评估](docs/model-evaluation.md) · [Token 与性能](docs/autonomy-evaluation.md)

> **可离线验证：** [正式 v1.4.0](https://github.com/Gray2006/AGH-CGK/releases/tag/v1.4.0) 支持 DSH 新旧实测宿主、首次私有指南与安全增量更新。CGK 是实验性认知架构，不代表 AGI、真实情绪或模型权重自动训练；外部工具、权限及独立验收标准由宿主提供。

## 在对话之外使用 CGK

同一块板的供电要求从 12 V 改为 5 V，回放旧检查时该用哪个值？宿主可以按项目、对象和时间保存带来源的事实，按当时的规格复核结果。任务反复失败时，CGK 可以从实际成功过的替代方案中提名候选，再用两批新样本比较。通过复核后仍由宿主决定是否启用。

运行 `python examples/transfer_benchmark.py` 可比较独立探索、固定迁移和自适应迁移在三种阈值分布上的调用成本。
运行 `python examples/engineering_probes.py`，从分层目标中选择待测输入，对比独立探索和跨任务迁移在本仓库三个实际接口上的边界探测次数。
运行 `python examples/task_lifecycle.py` 可离线复现四步任务规划、逐步移除实验和设备输入变化后的推荐回退。

运行 `python examples/compose_tasks.py` 可以观察 CGK 从重复失败中组合操作，在库存补货和传感器读数清洗两个合成任务上寻找反例，再用新样本复核。宿主负责提供操作、判分和执行权限。无需聊天模型或网络。

安装后运行 `python examples/general_tasks.py` 即可离线体验规格变更、研究来源核对和排序策略比较。三个示例都使用合成数据。另可运行 `python examples/version_transfer.py`，用本仓库发布记录检验从整数排序向版本比较的策略迁移。[任务接入与边界](docs/general-tasks.md)

[通用任务学习](docs/general-learning-v1.md) · [事实演化与任务验证](docs/cognition-v11.md) · [动态预算与轻量化](docs/efficiency-v12.md)

## 对话体验与记忆示例

### 从日常聊天里记住一件小事

> **用户**　我喜欢用木片做书签，今天送出去了两张。
>
> **下一次会话**　你还记得我喜欢用什么做书签吗？
>
> **CGK**　木片。

用户同意并开启自动记忆后，系统可以从普通自述中提取“我喜欢用木片做书签”。下次能直接从原话找到答案，就在本地回答。语义接近但把握不足时，先问清楚。用户可以更正或删除记录，也可以只清空自动记忆。数据库保留明文，需要按用户隔离和保护。

[接入示例与隐私范围](docs/grounded-dialogue.md) · [独立记忆测试](docs/evaluation/everyday-held-out.jsonl) · [给同一段经历起不同名字](docs/open-trial.md)

### 记住情绪的变化

> **用户**　我面试很紧张。
>
> **用户**　我面试焦虑是之前的事，现在我感觉平静。
>
> **下一次会话**　还记得我之前聊面试时的感受吗？
>
> **CGK**　记得。刚聊到面试时，你说自己有些紧张，后来又说已经平静下来了。

回忆过去时用过去的语气，当前感受以用户的新表达为准。用户说“先听我说”时，助手会留出倾诉空间。改口说“帮我安排练习”时，再接着原来的话题提供帮助。

[跨会话表达与求助切换](docs/continuity-trial.md) · [事件与情绪记忆](docs/episode-trial.md) · [情绪更正与隐私复核](docs/context-commit-reliability.md)

### 让反馈改变后续表达

如果同一场景下，用户反复对连串追问给出负反馈，系统可以提出“只追问一个真正缺失的信息”这样的改进方向。候选要在两批新问题上分别通过复核。即使多数评审偏向候选，出现虚构前情、违背倾听要求或某项指标退步，也会暂停采用。

[生成检查、候选复核与 35B 对照](docs/grounded-dialogue.md) · [自主研究与补证](docs/social-learning.md)

在模拟 70 天的 35B 复测中，四次跨会话追问都从本地记录找到了答案。换说法的独立测试仍有漏召回，改写也可能引入新的猜测。两项功能默认关闭。[查看完整对话与失败案例](docs/grounded-dialogue.md#最终长期复测)

CGK 是面向 AGI 的实验性认知架构，目前尚未达到 AGI。内部情感是计算状态，不代表意识或主观感受。学习与迭代发生在应用层，不自动训练模型权重。

## 使用场景

| 场景 | 系统的处理方式 |
| --- | --- |
| “我准备了很久，没通过面试，很失落。” | 从具体处境、表达空间、努力角度选择情绪表达策略，不机械劝人振作。 |
| “以后说话别那么直白，温柔一点。” | 记住情绪表达偏好，并从用户对实际回复的反馈调整场景级表达策略。 |
| “我把又怕又期待的状态叫作小风筝。” | 在治理预算内保存组合词义，跨会话可回忆、更新、撤销。 |
| 用户授权主动交流，几天前提过面试。 | 到约定时机，经本地筛选后主动问候，例如“面试怎么样了？”；用户未回应时不反复追问。 |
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

| 需要的能力 | 接入方式 |
| --- | --- |
| 只记录用户明确指定的内容 | [按用户传入 LocalNotebook](docs/paired-notes.md)，默认不自动保存普通对话 |
| 提取日常自述 | 经用户同意设置 `LocalNotebook(path, automatic=True)`，可传入本地编码器 |
| 检查模型草稿 | 设置 `grounded_dialogue=True`，比较 `dialogue_review` 中的草稿与最终回复信号 |
| 从反馈提名改进方向 | 同时开启 `longitudinal_feedback=True`，使用 [paired_trial.report()](docs/grounded-dialogue.md) 查看证据 |

**跨会话跟进目标**（可选）。用户把学陶艺的原因从“放松”更正为“陪家人”后，下次问起原因，系统会优先取回更正后的记录。支持按目标撤回。开启风格复核后，系统用后续反馈检验早期发现的偏好，效果下降时暂停采用。[接入、隐私边界与双模型对照](docs/goal-trial.md)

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

### 表达偏好与研究反馈

- **交流节奏**。多次出现短分句或连贯长句后，系统会调整生成提示。节奏只保存 −4 到 4 的计分。用户明确说“以后可以偶尔开玩笑”后，轻松闲聊才会收到幽默提示。“这次别开玩笑”只影响当轮。
- **策略回退**。创建 `RelationLayer(ctx, longitudinal_feedback=True)` 后，可用 `chat.expression_evaluation()["strategy_rollbacks"]` 查看暂时避开的策略和表现较好的同场景策略。在最近 64 条记录内，每个策略至少需要 4 条有效反馈。最近 4 条中一个策略最多 1 条正评，另一个至少 3 条正评时，暂停选择前者。求助轮次、未调用模型和带质量警告的记录不参与比较。反馈撤销或记录过期后重新计算，基础分不被回退操作改写。
- **研究优先级**。启用自主研究后，`CognitiveKernel.tick()` 的研究结果包含 `question` 和 `unlocks`。前者会根据上次的证据冲突、来源不足或已学状态调整，后者表示完成该主题能直接解锁多少个后续主题。查阅仍使用宿主授权的公开查询词，并受原有预算和冷却时间限制。

### 观察长期效果

开启 `longitudinal_feedback=True` 后，`chat.expression_evaluation()["strategy_trends"]` 按策略列出前后两组各 4 次有效反馈的正评数。两组按回复发出顺序排列，正评数减少至少 2 次标记为 `declining`，增加至少 2 次标记为 `improving`，其余为 `stable`。少于 8 次有效反馈时省略该策略。趋势用于观察，自动回退仍需有同场景的替代策略。

`kernel.research_evaluation()` 汇总最近 96 条认知日志中带计量字段的已完成研究，包含尝试、晋升、复核未变、预计解锁和实际解锁次数。一次研究的 `unlocks` 是调度时的估计，`unlocked` 统计成功晋升后新满足全部前置条件的待研究主题。重复尝试可能多次预计解锁同一主题。解锁仅表示先决条件已满足，仍需遵守预算和冷却期，也不代表下游研究已经成功。

### 如何自动跟进

- **研究**。宿主启用 `AutonomyPolicy(enabled=True)` 并调用 `tick()` 或 `run()` 后，即使没有新消息，系统也会在授权目录中选择问题。高优先级目标会提高缺失前置主题的分数。成功学习后，`unlocked_topics` 列出实际解锁的主题，下一轮优先考虑其中尚未尝试的主题。研究结果的 `focus` 给出选择原因。复核资料没有变化会降低常规复查权重。
- **发现薄弱技能**。同一活动版本的两个不同宿主样本连续失败时，下一次到期复查提高优先级，提出反例问题（`failure_review`）。取回相同资料不会清除失败记录。连续三次失败仍走原有回退或暂停流程。查询词、每日上限、冷却时间和独立验收规则不变。
- **试用替代表达**。启用长期反馈后，某策略的前 4 次有效评价至少 3 次正评、随后 4 次最多 1 次正评，且没有表现稳定的替代项时，系统可以在同场景尝试一个样本较少且没有负评的策略。只在原策略本会被选中时替换，求助轮次除外。64 条记录窗口内最多试用 4 次，未评分也占次数。出现负评或质量警告时停止试用。
- **核对效果**。`expression_evaluation()` 的 `strategy_trials` 显示候选项，`replacement_review` 只使用实际替换后的有效反馈。最近 4 次替换中至少 3 次正评才标为 `improved`。不足 4 次显示 `insufficient`。这是小样本观察，不能证明因果关系。
- **对话表达**。动态表达区分同时出现的感受和先后变化。连续两次以问句收尾、使用劝慰句式或重复对仗结构时，下一次合适的情感回应会收到调整措辞的提示。判断在本地完成，不把用户原话拼进系统指令。

### 在执行前比较研究方案

调用 `kernel.research_plan(ctx)` 可以只读查看授权目录中的知识缺口、上次证据质量、剩余冷却时间和当日可用次数。该调用不查询外部资料、不扣预算。暂停待复审的技能不会占用研究名额。返回值中的 `choices` 按实际调度使用的分数排序，每项包含以下信息。

| 字段 | 含义 |
| --- | --- |
| `goal`、`steps` | 当前候选所服务的阶段目标，以及按依赖顺序排列的待学主题 |
| `if_promoted` | 如果该主题通过验收，哪些主题的前置条件将全部满足 |
| `if_invalidated` | 如果该技能失效，哪些已启用的下游主题会失去必要支持 |
| `if_deferred` | 如果暂缓这一项，当前排名最高的其他可选主题 |

计划会随技能状态与证据变化重新计算。实际 `tick()` 还需处理主动对话、预算预留和验收，计划不承诺完成时间。

### 比较策略和复盘失败

`AutonomyPolicy(research_strategy="balanced")` 默认综合考虑知识缺口、近期目标和复查需求。改为 `unlock` 时，按预计解锁数与晋升预测的乘积排序。改为 `protect` 时，优先复核连续失败的技能，再按依赖它的活动主题数量排序。调用 `kernel.research_plan(ctx)["strategies"]` 可在同一快照上比较三种策略的首选主题、最少尝试次数、剩余额度是否够用和受影响的下游主题数。最少次数假定每一步一次成功，不估算货币成本。

首次研究检验资料能否相互印证，复核时检验资料主张与当前技能文本是否一致。`tick()` 返回 `hypothesis`、`hypothesis_result` 和 `reflection`。文本变化仅表示字面差异，来源一致也不能证明真实。独立回放与宿主契约仍然生效。未解决的问题写入 `gaps`，后续研究会针对问题提问。只有证据通过多样性检查且新版本晋升时才计为修正成功。重新查到相同资料不会清除问题。

`evidence_patterns` 按阶段和证据类型汇总至少两个主题、三次已评分研究的结果，同时列出晋升、未变和失败次数。统计来自有限历史，不作为自动启用技能的依据。

### 跨天进度与预测校准

`kernel.research_plan(ctx)["goals"]` 显示各目标的首次和最近尝试时间、累计尝试次数、当前完成数与剩余步骤。进度按当前技能重新计算。前置技能暂停或需要复核时，已达成的目标也会重新标记。最近 14 天尝试过的未完成目标及其前置步骤会获得少量调度加分。每个目标保留最近 16 次尝试，不保存检索正文。

`promotion_forecast` 估计本次研究产生晋升的概率。它只预测流程结果，不能用来衡量知识真假。首次学习与复核分别统计。系统借用同阶段其他主题的晋升比例作为先验，再结合当前主题记录。至少 4 条可评分结果后，平均偏差会反向修正下一次预测，单次修正最多 0.1。

- `calibration` 的 `brier` 为事前概率与实际晋升结果之间的均方误差，越低越好。`bias` 为预测减实际的平均值，正值表示偏高。样本少于 4 条时不判断趋势。复核未变按未晋升计算，预算拒绝、快照冲突和待评估等记录不参与打分。
- 至少两个主题合计出现 3 次同类证据问题时，`recurring_issue` 标出重复问题。某主题在同一阶段凭多来源证据通过晋升后，早于这次晋升的该主题问题退出重复计数，历史预测误差仍保留。时间相同或缺失时保留问题记录。后续首次查阅会调整问题措辞，检索仍使用原授权查询词，独立验收条件保持不变。

### 情绪线索对照实验

`affective_reading.cause_cue` 只反映当轮文字线索，例如等待消息、期待落差、付出未被看见或原因不明。提示使用预设短语，不将用户原话写入系统指令。识别采用保守的中文规则，可能漏判或误判。

[60 天合成时间线](examples/appraisal_timeline.py) 在 10 个模拟日期分别恢复会话。以下两条命令只检查提示，输出中的回复为 `null`。在两条命令末尾分别加上相同的 `--gguf 模型路径`，可用本地 ChatML 模型和 `llama-cpp-python` 生成回复、记录用量，供独立评审。基线只关闭情绪原因识别。

```bash
python examples/appraisal_timeline.py --baseline
python examples/appraisal_timeline.py
```

同一类话题在最近 30 天出现明确的情绪变化时，动态表达可用固定提示调整语气，例如从紧张转为释然。相同类别不代表同一件事。关闭情绪记忆或使用隐私模式时不会引用这些历史线索。

### GPT 接入与离线回放

本机已部署兼容 OpenAI 的推理服务时，可用 `python examples/appraisal_timeline.py --local-model deepseek-v4.1-flash --port 8000`。请替换为服务在 `/v1/models` 实际列出的 ID。示例名称来自项目的第三方预设，不能证明权重版本。服务负责聊天模板，脚本仅连接本机端口，不加载云端密钥。加 `--baseline` 运行对照组。

`python examples/appraisal_timeline.py --replay` 读取[本次对话中编写的固定示例](docs/evaluation/appraisal-session-drafts.json)，每题只有一条草稿，不调用 API。它能检查项目如何处理已有回复，不能评估实时模型生成效果。

实时对照需要在环境中安全配置 `OPENAI_API_KEY` 并允许 HTTPS 访问 `api.openai.com`。以下两条命令会把合成用例及相关上下文发送到官方接口，按 API 用量计费。默认模型为 `gpt-4.1-mini`，请求设置 `store=false`。请分别保存输出并独立评阅回复。实验脚本不使用自定义代理地址或其他供应商作为替代。

```bash
python examples/appraisal_timeline.py --openai --baseline
python examples/appraisal_timeline.py --openai
```

应用接入时设置 `CGK_REAL_LLM=1` 和 `CGK_LLM_BACKEND=openai`，使用 `agh_cgk.adapters.llm_real.from_env()`。实验脚本的 `--openai` 选项独立启用真实调用。

### 跨领域迁移与条件比较

运行 `python examples/transfer_rules.py`，将编辑出版流程映射到软件交付。宿主提供符号对应关系和目标领域正反例。`review_transfer` 检查每个例子，并逐条移除规则验证其是否对至少一个正例有实际作用。案例不符或规则缺少验证时，返回空规则集。通过后可用 `compare_interventions` 修改基础条件，比较新增、失去和仍然成立的推论。结论限于输入规则，不代表现实因果验证，也不会自动写入技能库。

### 指定长期表达习惯

“以后请用完整句，语气正式一点”可覆盖从历史聊天中推测的分句节奏与语气。“这次用短句，用口语”仅对当前回复生效。“以后恢复默认表达风格”清除节奏、语体和幽默偏好，保留其他个人设置。使用 `persist_state` 与 `load_state` 跨会话保留设置。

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

- **接入 DeepSeek Harness（DSH）**：[原生插件和真实宿主接入](integrations/dsh/README.md)，直接调用本地 CGK 内核，模型仍由 DSH 负责生成；长期风格学习需显式开启。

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

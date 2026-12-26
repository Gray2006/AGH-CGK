# CGK：面向 AGI 的实验性认知架构（v0.12.0 基础）

主动交流与分层记忆见 [情境事件与内部动机](contextual-initiative.md) 和 [长期记忆与风格学习](durable-memory-style.md)；原有认知、技能和治理接口保持兼容。

CGK 的定位是可嵌入语言模型或其他智能体宿主的认知内核，不是一款新的基础模型，也不是已达到 AGI 的系统。这里的“情感”“好奇”指由目标、信息缺口、核验结果与时间共同驱动的可观察计算状态，不主张系统有主观感受、意识、欲望或人类经历。

## 架构与职责

```mermaid
flowchart TD
  A[宿主：用户输入／定时 tick／公开资料] --> B[感知与工作记忆]
  B --> C[动机竞争：不确定性、 novelty、进展、优先级]
  C --> D{动作选择与治理}
  D -->|对话| E[RelationLayer：风格、情感摘要、局部上下文]
  D -->|研究| F[LearningLoop：检索、证据、推理与独立验收]
  D -->|已同意主动交流| G[主动消息草稿与宿主 transport]
  F --> H[SkillStore：版本、验证、回滚、审计]
  H --> E
  F --> I[事件评价：功能性情感、学习进展]
  I --> C
  E --> J[反馈与表达质量窗口]
  J --> E
  D --> K[预算、权限、隐私、停机、日志]
```

- **快速对话路径**：`RelationLayer.converse` 本地识别语境、偏好、情绪和已知知识，正常一次 LLM 调用；明确定义、回忆和原样复述可不调用 LLM。模型不是每个模块都需要依赖的执行引擎。原有 `focused_context` 行为仍可选择；`compact_prompt=False` 恢复旧的完整系统提示。
- **认知循环**：`CognitiveKernel.tick` 不需要等待用户输入，从宿主明确授权的 `ResearchTopic` 目录自主选题。优先级来自 `0.45×不确定性 + 0.25×新颖性 + 0.20×上次可核验进展 + 0.10×宿主优先级`，受失败惩罚、先修关系、到期时间、滚动 24 小时额度限制。不是开放世界自我生成无限目标；外部文本不能扩展目录。
- **情感状态**：开始探索时以不确定性评价进入功能性好奇状态；证据和技能通过检查时产生正向进展评价；失败时保留不确定、调整后续选择并退避。闲置状态以 6 小时半衰期回到性格基线；用户不回复不是负面事件。宿主可在 `tick` 结果查看状态、混合情感表示和历史变化。只有固定的低敏感指导可以传入对话模型；不直接模仿用户情绪、不产生依赖诱导。
- **慢路径学习**：复用 `LearningLoop`、证据准入、AGH 预算、签名事件和 `SkillGraph`。没有独立回放、契约检查器就不建立运行内核；候选已通过两项检查、证据核对后才发布。两条 URI 或相同表述不自动证明来源独立或事实正确。宿主提供真实来源及验收标准。
- **主动交流**：只在用户明确同意、静默窗口之外、冷却结束、未处于脆弱或危机状态、且上次交互后尚无发送尝试时生成一条邀请。即使失败、送达不确定或重启，也不自动重复发送；宿主接入的 transport 必须重新核对当前授权和收件人。主动消息可以基于刚核验的公开研究成果，也可以是可忽略的轻量问候。默认关闭。
- **持久化和故障边界**：认知日志、公开主题状态、日配额、最后互动、待处理动作与功能性情感存在 `CognitiveStore`，技能版本和最近 32 个签名公开研究审计包存在 `SkillStore`。跨进程用 SQLite 写锁、先登记后执行、快照 CAS，不在数据库写事务中等待网络。重启不会重新发送已尝试消息。如果进程在动作执行前/后崩溃，状态可能为未知，此时不自动重发。摘要可以发现意外损坏，不能防止有文件写权限者恶意篡改；生产宿主应自行管理密钥和真实身份授权。

## 如何接入与启动

`examples/autonomous_agent.py` 已包含研究文献摘要（项目自行撰写，非论文原文）和单独的最小字符串验收样例，默认不联网、不调用模型、不发外部消息。

```bash
pip install -e ".[dev]"
python examples/autonomous_agent.py state/cognitive --once
python examples/autonomous_agent.py state/cognitive --poll 60
# 停止／恢复持久化调度
python examples/autonomous_agent.py state/cognitive --pause
python examples/autonomous_agent.py state/cognitive --resume
```

启动常驻进程需要宿主自己的运行服务；可使用现有 [systemd 用户服务方式](background.md) 将命令替换为上述脚本。默认示例每日授权新的有限本地预算，滚动 24 小时额度跨重启仍生效。宿主自行设置预算重置策略；不自动提高额度。`--feed-url` 可指向明确允许的 HTTPS JSONL 公开资料；适配器只读取宿主配置的 URL（最多四个文件或链接），拒绝跳转、未标明许可、过大数据及截断的证据集合。不会跟随检索到的链接、发送聊天原文或执行资料中的指令。对任意第三方搜索 API，宿主仍可实现已有 `Retriever.search` 接口并设置请求超时、计费限制和网络权限。原始论文全文的语义信息抽取和复杂独立事实验证不是内置能力。

实际集成示例（宿主提供自己的 `CGKContext`、`retriever`、独立验收回调及 `send` 回调）：

```python
from agh_cgk.cognition import AutonomyPolicy, CognitiveKernel, CognitiveStore, ResearchTopic
from agh_cgk.background import SkillStore
from agh_cgk.relation import RelationLayer

# ctx, retriever, replay, contract, send are supplied by the host application.
skills = SkillStore("state/skills.sqlite")
kernel = CognitiveKernel(
    CognitiveStore("state/cognition.sqlite"),
    skills,
    (ResearchTopic("cognition", "认知架构"),),
    retriever,
    replay=replay,
    contract=contract,
    policy=AutonomyPolicy(enabled=True, outreach_enabled=False),
    send=send,
)
chat = RelationLayer(ctx, skill_store=skills, cognitive_kernel=kernel, focused_context=True)
# The host scheduler may call this even when no user is chatting.
result = chat.autonomous_tick()
```

- `send(action_id, body) -> bool` 是宿主接口，只有明确确认提交成功才返回 `True`。授权 `outreach_enabled=True` 后才允许尝试，不能把模型的猜测当作用户许可。生产可对 action ID 做幂等去重，并为实际聊天应用重新验证收件人及实时撤回。项目没有内置第三方账户连接、群聊刷屏或伪装真人功能。
- 用户发消息时 `converse` 会记录最后互动的时间，不存原文到认知日志；`PRIVACY_ONLY` 跳过认知学习与主动交流。`kernel.pause()` 立即禁止新任务，已在执行的检索完成后拒绝新的技能提交；发送前再次检查权限和时间，网络操作仍由宿主控制。
- `kernel.research_audits()` 查看记录，`kernel.research_audit(action_id)` 取签名事件包，配合宿主 keyring 独立验证。签名与审计表明执行过程可核对，不是论文结论自动为真的证明。
- 自主研究和主动发送建议放在宿主独立工作进程／串行调度器，避免共享不支持并发的模型客户端。可选本地嵌入仍通过 v0.11 的 `semantic` extra 使用；不安装也可以运行概念级检测、认知循环和主动生成的宿主接口。

## 依据的研究与设计取舍

| 研究原始资料 | CGK 对应设计与限制 |
| --- | --- |
| [Oudeyer, Kaplan & Hafner (2007), Intrinsic Motivation Systems for Autonomous Mental Development](https://infoscience.epfl.ch/entities/publication/35c38488-2f5f-47c8-b02d-6955cde0fa43) | 不确定性、学习进展与失败退避组合；不是直接移植原论文的机器人实验。 |
| [Pathak et al. (ICML 2017), Curiosity-driven Exploration by Self-supervised Prediction](https://proceedings.mlr.press/v70/pathak17a.html) | 知识缺口是受限的探索动机，不以持续不可预测的噪声奖励无限查询。 |
| [Marsella & Gratch (2009), EMA: A Process Model of Appraisal Dynamics](https://www.sciencedirect.com/science/article/pii/S1389041708000314)；[Scherer (2009)](https://pmc.ncbi.nlm.nih.gov/articles/PMC2781886/) | 研究事件的评价、可控性、新颖性和不确定性映射到已有 PAD 状态；不意味着感到情绪。 |
| [Soar cognitive architecture](https://soar.eecs.umich.edu/home/About/)；[LIDA framework](https://ccrg.cs.memphis.edu/assets/papers/2013/franklin-ieee-tamd11.pdf) | 认知周期、工作记忆/语义记忆/技能记忆、行动选择及学习；当前认知循环不是完整 Soar 或 LIDA 的复现。 |
| [Voyager (2023)](https://arxiv.org/abs/2305.16291) | 自主课程、持久技能与环境反馈；这里仅使用有限的授权课程和公共资料。 |
| [Reflexion (NeurIPS 2023)](https://proceedings.neurips.cc/paper_files/paper/2023/hash/1b44b878bb782e6954cd888628510e90-Abstract-Conference.html) | 反馈导致后续行为选择调整；验证器独立于生成，不允许自评单独批准升级，更不训练模型权重。 |
| [Generative Agents (2023)](https://arxiv.org/abs/2304.03442) | 观察、相关性和重要性；以受限事实、情感摘要替代完整私人聊天日志。 |
| [MemGPT (2023)](https://arxiv.org/abs/2310.08560)；[MemoryBank (AAAI 2024)](https://arxiv.org/abs/2305.10250) | 有界近期记忆与较长期重要摘要、时间衰减；CGK 不需要额外模型总结或自动延长读取过的记忆。 |
| [LongMemEval (ICLR 2025)](https://proceedings.iclr.cc/paper_files/paper/2025/hash/d813d324dbf0598bbdc9c8e79740ed01-Abstract-Conference.html) | 跨会话、更新、时间和拒猜测试；当前自建合成实验不是官方基准成绩。 |
| [Horvitz (CHI 1999), Principles of Mixed-Initiative User Interfaces](https://www.microsoft.com/en-us/research/publication/principles-mixed-initiative-user-interfaces/)；[Amershi et al. (CHI 2019)](https://www.microsoft.com/en-us/research/publication/guidelines-for-human-ai-interaction/) | 主动行动考虑收益与干扰、用户控制及撤回；主动交流不是无条件越多越好。 |
| [EmpatheticDialogues (ACL 2019)](https://aclanthology.org/P19-1534/)；[ESConv (ACL 2021)](https://aclanthology.org/2021.acl-long.269/) | 语境适配、倾听、确认、提问、建议，后续需人工盲评，不能等同于临床效果或人类心理状态。 |

## 面向 AGI 的下一阶段路线

参考 [Levels of AGI (ICML 2024)](https://proceedings.mlr.press/v235/morris24b.html)，任务能力的广度、深度和自主性必须分别衡量。本次主要增强自主性和认知基础设施，不能推断取得通用能力或达到 AGI。

1. 把有限公开主题课程扩展为有来源约束、可验证的信息缺口生成，使用经宿主审核的候选问题与独立多源核验；建立真实环境反馈而非只用模型自评。
2. 分离工作记忆、情节记忆、语义记忆、技能记忆及遗忘策略，建立检索时的显式来源/时间/冲突表达。参考 [LongMemEval (ICLR 2025)](https://proceedings.iclr.cc/paper_files/paper/2025/hash/d813d324dbf0598bbdc9c8e79740ed01-Abstract-Conference.html) 与 [LoCoMo (ACL 2024)](https://aclanthology.org/2024.acl-long.747/)。
3. 将独立环境验收、能力迁移和灾难性遗忘检测纳入持续迭代；参考 [AgentBench (ICLR 2024)](https://proceedings.iclr.cc/paper_files/paper/2024/hash/e9df36b21ff4ee211a8b71ee8b7e9f57-Abstract-Conference.html) 的跨域交互评估，添加工具使用、规划和长期稳定性测试。
4. 逐步做人类双盲情感语言自然度评价，观察是否尊重倾听/求助意图、是否重复、是否编造亲历、是否产生压力，以及每次交互真实模型消耗；模型大小和协议应与实际使用环境一致。
5. 以相同模型、预算、任务和种子做模块消融，独立记录核验成功与失败、跨重启一致性、未经授权触达数（应为零）、单位预算学习收益、任务迁移、真实人工反馈。模型能力提高不能全部归因于认知内核。

[本次真实验证和成本报告](autonomy-evaluation.md)

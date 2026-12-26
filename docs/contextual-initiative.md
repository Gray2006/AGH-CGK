# v0.13.0：近期事件、开放话题与功能性情感驱动的主动对话

本版本在 v0.12.0 的持续认知循环上增加触达意图竞争。用户无需当下发消息，宿主定时调用 `CognitiveKernel.tick()`，内核在授权条件下自行选出值得发起的对话。它不是固定时刻发问，也不是模拟主观意识；功能性好奇/积极兴趣是计算状态，不代表人类情感、依赖或真实需求。

## 三类主动意图

| 触发来源 | 示例 | 本地决策 |
| --- | --- | --- |
| 近期个人事件／开放话题 | 用户明确说“我明天要面试”，在约定时间过去后可问面试进展 | 有限事件目录、到期时间、鲜活度、一次尝试、是否已撤回 |
| 宿主确认的公开动态与自主研究进展 | 经宿主确认公开新闻线索，或自己的研究技能完成核验 | 已授权公开主题、来源引用摘要或签名研究审计，不凭空陈述新闻细节 |
| 内部功能性好奇和积极兴趣 | 自动研究没有找到足够证据后，内部不确定性保持较高，产生讨论公开主题的意图；也可以由宿主报告一个真实任务进展 | 自主事件评价状态、当前公开主题、阶段一次性、随时间衰减，不把没有得到用户回复当作负面事件 |

本地优先级采用事件新鲜度（0.87–0.97）、已核验公共研究更新（0.82）、内部好奇／积极兴趣（约 0.55–0.82）、可选的无事件闲聊（0.3）。只有同时满足现有治理和联系限制才可能产生一次模型调用，选中后**最多一次**短消息生成，草稿未通过则拒绝，不增加第二次模型调用。该评分是保守的设计启发式，不是人类兴趣预测或意识测量。

## 隐私、记忆与保护

- **默认不启用。** 需同时启用 `enabled`、`outreach_enabled` 和对应的 `contextual_outreach`／`affect_outreach`。旧版无情境模式仍可使用；如果开启新模式，默认不再做无来源的定时泛问候。`allow_idle_checkin=True` 可单独恢复这一选项。
- 本地聊天识别只接受有限、明确第一人称、非敏感、没有归属歧义的句子，如面试、考试、学习、项目、作品、旅行、会议等九类。自动识别是保守规则，不是开放世界事件提取；不存原始聊天、人名、身份信息、地点、私人结果或推测的情绪。相对日期是粗略到期参考而非实际日历事件；问候不能假定安排已发生、成败或当前情绪。
- 宿主可以用 `event_catalog={"host_music": "音乐练习"}` 新增至多 16 个安全自定义结构化类别；这些属于明确配置，不会由模型或检索文档随意产生。宿主确认的公开事件须提供已授权研究目录内主题及来源引用；只保留引用哈希，不抓取新闻中任意链接、不推断用户所在地点。
- 记忆至多 12 条，事件到期后两天失效，下一次调度清除。最多保留一笔每类别/主题的最新记录；相近重复提及不会反复创建，同一次尝试失败也不重发。用户可明确要求不再跟进某主题或撤回主动交流；`forget_recent_events` 清除记录，`set_event_followup`/`set_outreach_consent` 由宿主根据用户明确选择调用。私密模式不记录活动和事件，仅允许明确撤回联系权限这一控制；任何发送都在非私密、有效同意下进行。严重困扰的高精度局部线索只令触达暂缓 24 小时，不诊断、不保存线索、不开启主动危机聊天。
- 保存 `last_user`、互动版本、发送尝试标识、静默时段、冷却、每日上限、事件消耗及内部评价阶段。用户未重新主动联系前不会连续发送；重启及发出状态不明也不会重试。已生成草稿在发送前重新核对事件、许可和互动版本；宿主 transport 必须再检查当前收件人授权。内部负面状态或用户沉默不会生成催回复、诉诸情感压力、声称需要陪伴的消息。
- 草稿检查阻止假装亲历、编造成败和过度依赖等高精度风险；若模型输出多余写作说明，只在恰好存在一个独立引用行时本地提取；多个候选、无法核验的断言、无主题或群体称呼等拒绝。启发式检查无法保证所有语义错误，生产宿主仍可把高风险动作交给独立验收。
- v0.12 的 schema-1 认知数据库按完整性摘要检查后惰性迁移为 schema-2，旧配额、最后互动、技能和情感数据不清空，不重新发送已经尝试过的信息。原 `note_user_activity(ctx)` 入口继续有效。普通对话没有新增模型调用；不启用功能时无后台网络和个人事件保存。

## 接入方式

宿主提供自己的 `CGKContext`、`Retriever`、独立验收器和消息发送适配器，参见 [v0.12.0 架构说明](cognitive-architecture.md)。

```python
from agh_cgk.cognition import AutonomyPolicy, CognitiveKernel, CognitiveStore, ResearchTopic
from agh_cgk.background import SkillStore
from agh_cgk.relation import RelationLayer

skills = SkillStore("state/skills.sqlite")
kernel = CognitiveKernel(
    CognitiveStore("state/cognition.sqlite"),
    skills,
    (ResearchTopic("motivation", "内在动机"), ResearchTopic("architecture", "认知架构")),
    retriever,
    replay=replay,
    contract=contract,
    policy=AutonomyPolicy(
        enabled=True,
        outreach_enabled=True,
        contextual_outreach=True,
        affect_outreach=True,
        outreach_daily=1,
        utc_offset_minutes=480,
    ),
    send=send,
    event_catalog={"host_music": "音乐练习"},
)
chat = RelationLayer(ctx, skill_store=skills, cognitive_kernel=kernel, focused_context=True)
```

（`ctx, retriever, replay, contract, send` 均由宿主提供。`send(action_id, body) -> bool` 要校验实际收件人和许可，并支持幂等。）

- 用户直接对话时，`chat.converse(user_message="我明天要面试。")` 会记录明确且非敏感的类别及粗略到期时间。宿主结构化事件也可直接调用 `kernel.note_recent_event(ctx, category="host_music", phase="open", due_ms=...)`（毫秒，限定未来七天以内）。
- 有**经过宿主确认**的公开动态时，调用 `kernel.note_public_update(ctx, topic_key="architecture", source_ref="your-stable-public-event-id")`；来源引用只存 SHA256，生成仅针对话题，不自动声称理解新闻全文。
- 宿主内部任务反馈可调用 `kernel.note_internal_event(ctx, signal="curiosity", topic_key="motivation")`，支持 `curiosity`、`progress`、`uncertain`。已有的无人值守研究任务也会自动产生评价状态，不要求宿主人工调用该接口。
- 宿主定时调用 `chat.autonomous_tick(user_state="normal")`，或者使用已有 `kernel.run(...)`。返回 `motivation` 和 `score` 反映本次意图选择；事件、公开动态和功能性情感是独立来源。若用户不想主动交流，调用 `kernel.set_outreach_consent(False)`，恢复必须重新获得明确同意。

更多参考：此前 [Oudeyer 的内在动机](https://infoscience.epfl.ch/entities/publication/35c38488-2f5f-47c8-b02d-6955cde0fa43)、[EMA 情感评价模型](https://www.sciencedirect.com/science/article/pii/S1389041708000314)、[Horvitz 混合主动交互](https://www.microsoft.com/en-us/research/publication/principles-mixed-initiative-user-interfaces/)、[人机交互指南](https://www.microsoft.com/en-us/research/publication/guidelines-for-human-ai-interaction/)。这些研究启发了选择机制与用户控制，CGK 不宣称复现论文全部功能或达到 AGI。

## 验证设置

`examples/contextual_initiative_eval.py MODEL --threads 4` 使用真实本地 Qwen2.5-3B-Instruct GGUF Q4_K_M；可加 `--deepseek-direct` 使用本地 DeepSeek-R1-Distill-Qwen-1.5B Q4_K_M 的非官方短答诊断设置；模型与量化 SHA256 见 [v0.12.0 评估](autonomy-evaluation.md) 和 [DeepSeek 实验报告](deepseek-evaluation.md)。模拟时钟和合成个人事件，发送适配器只写入本地捕获列表，**没有真实外部用户消息**。同组事件包含未到期、重启后面试跟进、未回应时不重复、内部好奇（无研究更新）、宿主公开动态、自动研究无证据后内部好奇。

### 最终真实模型实测结果

| 运行条件 | 实际 Qwen 3B | 实际 DeepSeek 1.5B 蒸馏版 |
| --- | ---: | ---: |
| 到期前、用户未回复、纯确定性研究的额外模型调用 | 0 | 0 |
| 候选主动消息生成次数 | 4 | 4 |
| 通过守卫、进入本地模拟 transport | 4 | 0 |
| 输入 Token | 409 | 461 |
| 输出 Token | 68 | 199 |
| 总 Token | 477 | 660 |

**Qwen 实测发送原文（未润色）：**

| 触发来源 | 实际消息 |
| --- | --- |
| 用户曾说“我明天要面试”，在到期及重启后 | 面试怎么样了？ |
| 宿主报告实际内部任务的好奇信号，当前没有研究更新 | 嘿，最近对内在动机挺好奇的，想和你聊聊这个话题，你有什么想法或者体验吗？ |
| 宿主确认的公开更新线索 | 主题「认知架构」近期有新动态，想讨论一下可以吗？ |
| 独立模拟用户中，后台自动开始研究、未找到足够证据，内部不确定性衰减后选择好奇对话 | 嘿，最近对认知架构挺感兴趣的，想和你聊聊这个话题，你有什么看法或者了解的吗？ |

第四项未调用 `note_internal_event`；研究循环自身触发了功能性情感评价，由选择器竞争得到动机 `curiosity`，不存在已发布更新或用户主动提问。模型只生成话题邀请，没有编造研究已经证明的内容。三项前置控制（未到期、还未回应、纯研究）没有新增模型调用；不发送时没有隐藏模型评分。Qwen 样例证明接入流程能够生成有情境的邀请，不证明每条措辞都足够自然或用户一定喜欢。DeepSeek 小型蒸馏模型在低 Token 的直接短答诊断仍容易输出写作说明、空答及多次相同词语；早期模拟中曾生成重复发言，通过本地重复和错误身份条件修复后，重跑的四个无效草稿全部拒绝。没有人类满意度、官方 DeepSeek 在线质量或规模化效果推论。

原始可审查记录：[最终 Qwen](evaluation/contextual-v0130-qwen.jsonl) · [最终 DeepSeek](evaluation/contextual-v0130-deepseek.jsonl) · [DeepSeek 修复前的合成诊断记录](evaluation/contextual-v0130-deepseek-before-repeat-guard.jsonl)。

## 自动化验证

Python 3.11、3.12 各 **562 项**测试全部通过（保留 v0.12.0 的 541 项原测试，新增 21 项）。主要覆盖：明确授权、事件识别和去标识化、跨重启到期、主题撤回、静默时段、隐私模式控制、事件过期、同一互动防重、功能性好奇和积极信号选择、从自动研究受阻直接触发好奇、公开事件、宿主自定义类别、事实和重复草稿拦截、草稿生成过程中的撤回、schema-1 懒迁移。Ruff lint/format 通过。

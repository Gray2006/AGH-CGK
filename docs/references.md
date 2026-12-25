# 参考文献与开源项目

本页记录 AGH-CGK 各项设计决策引用的论文、标准与开源项目；不引用未实际核对的内容。
每条都写明落地位置（代码/文档），便于审计与追溯。

## 1. 预算估算与不确定性（P0）

- **Angelopoulos, A. N., & Bates, S. (2023). A Gentle Introduction to Conformal Prediction and
  Distribution-Free Uncertainty Quantification.** arXiv:2107.07511. <https://arxiv.org/abs/2107.07511>
  - 落地：`ledger_adapter/estimator.py` 的 `conformal_interval` / `conformal_estimate`，采用有限样本分位
    `ceil((n+1)(1-alpha))/n`（split conformal 的秩定义），以观测中位数为中心构造对称区间；
    预留取区间上界，冷启动继续用历史/静态估计。
- **Li, J., Monroe, W., Jurafsky, D., & Galley, M. (2016). A Diversity-Promoting Objective Function
  for Neural Conversation Models.** arXiv:1510.03055. <https://arxiv.org/abs/1510.03055>
  - 落地：`skills/diversity.py` 的 Distinct-n 指标（`distinct_n_order` 默认 3）与阈值 `min_distinct_n`。

## 2. 透明日志与外部可验证（P0/P4）

- **Laurie, B., Langley, A., & Kasper, E. (2013). RFC 6962: Certificate Transparency.**
  <https://www.rfc-editor.org/rfc/rfc6962>
  - 落地：`federation/rfc6962.py`。使用 RFC 6962 的域分离哈希（叶子前 0x00、节点前 0x01）、
    Merkle Tree Hash 递归定义、audit path 与 consistency proof 验证算法；支持签名树头（STH 的简化字段）。
  - 测试覆盖 size 1..16 的全部 inclusion/consistency 组合以及篡改/分叉检测。
- **Crosby, S., & Wallach, D. S. (2009). Efficient Data Structures for Tamper-Evident Logging.**
  - 理论背景：历史树型透明日志的包含证明；本项目采用 RFC 6962 的哈希构造。

## 3. Prompt 注入防护（P0）

- **OWASP GenAI Security Project. LLM01:2025 Prompt Injection.**
  <https://genai.owasp.org/llmrisk/llm01-prompt-injection/>
  - 落地：`retrieval/injection.py` 的 `InjectionGuard`（检索内容准入前检测指令覆盖、系统提示词套取、
    角色覆盖、工具调用伪造、凭据外传、分隔符逃逸）；`loop.search_and_ingest` 对命中高危信号的证据直接拒收。
- **Greshake, K., et al. (2023). Not what you've signed up for: Compromising Real-World LLM-Integrated
  Applications with Indirect Prompt Injection.** arXiv:2302.12173. <https://arxiv.org/abs/2302.12173>
  - 落地：检测对象限定为外部检索内容（间接注入面），并保留未信任数据包装 `wrap_untrusted`。
- **Wallace, E., et al. (2024). The Instruction Hierarchy: Training LLMs to Prioritize Privileged
  Instructions.** arXiv:2404.13208. <https://arxiv.org/abs/2404.13208>
  - 落地：`InstructionHierarchy` 明确系统策略 > 开发者任务 > 用户请求 > 未信任工具/检索数据。
- **CaMeL: Defeating Prompt Injections by Design (2025).** arXiv:2503.18813. <https://arxiv.org/abs/2503.18813>
  - 原则参考：把“数据流”与“控制流”分离；本项目用能力受限的更新租约（见第 4 节）与之呼应。
- **AgentDojo (ETH Zurich).** <https://github.com/ethz-spylab/agentdojo> / NeurIPS 2024 D&B
  - 参考其在工具调用资产上的注入评测思路；本仓库的污染压测数据集（`retrieval/real_sources`）提供离线版本。

## 4. 能力受限的授权委托（P1）

- **Birgisson, A., Politz, J. G., Erlingsson, Ú., Taly, A., Vrable, M., & Lentczner, M. (2014).
  Macaroons: Cookies with Contextual Caveats for Decentralized Authorization in the Cloud.** NDSS 2014.
  <https://www.ndss-symposium.org/ndss2014/ndss-2014-programme/macaroons-cookies-contextual-caveats-decentralized-authorization-cloud/>
  - 落地：`leases/attenuate.py`。`UpdateLease` 只能被「衰减」为更小的能力：不扩 scope、不增额度、
    不延 TTL、不增权限等级；每步记录父摘要，`verify_chain` 可离线核对。
- **Biscuit tokens.** <https://www.biscuitsec.org/>
  - 参考：去中心化、可离线验证的能力令牌；本项目用 `parent_digest` 链模拟，未引入外部格式。

## 5. 智能体与技能学习（设计背景）

- **Shinn, N., et al. (2023). Reflexion: Language Agents with Verbal Reinforcement Learning.**
  arXiv:2303.11366. <https://arxiv.org/abs/2303.11366>
  - 背景：用失败样本回流改进后续行为；本项目以 `flag` 触发新问题，但**不审计自由文本 CoT**，
    只记录结构化事件。
- **Wang, G., et al. (2023). Voyager: An Open-Ended Embodied Agent with Large Language Models.**
  arXiv:2305.16291. <https://arxiv.org/abs/2305.16291>
  - 背景：技能库的持续扩充；本项目用 `SkillGraph` + `UpdateLease` + 回滚约束“技能扩张”。
- **Sharma, M., et al. (2023). Towards Understanding Sycophancy in Language Models.**
  arXiv:2310.13548. <https://arxiv.org/abs/2310.13548>
  - 参考：谄媚是评估中需要标记的失效模式；本项目用 `sycophancy.flagged` 事件做规则审计，
    不直接惩罚用户。



## v0.4.0：逻辑思维链路、情感模拟与拟人对话

### 逻辑推理与验证

- **Wei, J., et al. (2022). Chain-of-Thought Prompting Elicits Reasoning in Large Language Models.**
  arXiv:2201.11903. <https://arxiv.org/abs/2201.11903>
  - 落地：`reasoning/program.py` 与 `reasoning/chain.py`；只审计结构化步骤与程序，不审计自由文本 CoT。
- **Wang, X., et al. (2022). Self-Consistency Improves Chain of Thought Reasoning in Language Models.**
  arXiv:2203.11171. <https://arxiv.org/abs/2203.11171>
  - 落地：`chain.py` 的 `self_consistency`（多数投票 + 置信度）。
- **Yao, S., et al. (2023). Tree of Thoughts: Deliberate Problem Solving with Large Language Models.**
  arXiv:2305.10601. <https://arxiv.org/abs/2305.10601>
  - 落地：`ThoughtTree` 的分支、评分、剪枝与最优路径。
- **Besta, M., et al. (2023). Graph of Thoughts: Solving Elaborate Problems with Large Language Models.**
  arXiv:2308.09687. <https://arxiv.org/abs/2308.09687>
  - 落地：`ThoughtNode`/`ThoughtTree` 的通用节点-边结构与 checkpoint 哈希。
- **Yao, S., et al. (2022). ReAct: Synergizing Reasoning and Acting in Language Models.**
  arXiv:2210.03629. <https://arxiv.org/abs/2210.03629>
  - 落地：`react_trace`（thought → action → observation 有界循环）。
- **Zhou, D., et al. (2022). Least-to-Most Prompting Enables Complex Reasoning in Large Language Models.**
  arXiv:2205.10625. <https://arxiv.org/abs/2205.10625>
  - 落地：`LeastToMost`（子问题分解、逐步求解、依赖前序答案）。
- **Lightman, H., et al. (2023). Let's Verify Step by Step.**
  arXiv:2305.20050. <https://arxiv.org/abs/2305.20050>
  - 落地：`StepVerifier`（过程级验证标记节点并过滤叶子）。
- **Madaan, A., et al. (2023). Self-Refine: Iterative Refinement with Self-Feedback.**
  arXiv:2303.17651. <https://arxiv.org/abs/2303.17651>
  - 背景：迭代自检思路；本项目只保留可审计的步级验证，不保存反思文本。
- **OpenAI (2024). Deliberative Alignment: Reasoning Enables Safer Language Models.**
  - 背景：推理与安全策略对齐；本项目以 T0/T1/T2 门与安全义务显式化替代。

### 情感模拟与共情

- **Ortony, A., Clore, G. L., & Collins, A. (1988). The Cognitive Structure of Emotions (OCC model).**
  - 落地：`user_relation/emotion.py` 的 `emotion_from_appraisal`（评价 → 情绪标签）。
- **Scherer, K. R. (2001). Appraisal considered as a process of multilevel sequential checking (CPM).**
  - 落地：`Appraisal` 维度（目标一致性、归因、确定性、可控性、新颖性、规范性）。
- **Marsella, S., Gratch, J., & Petta, P. (2010). Computational Models of Emotion.**
  - 背景：情绪计算架构；本项目只实现可解释的规则映射。
- **Liu, S., et al. (2021). Towards Emotional Support Dialog Systems (ESConv).**
  arXiv:2106.01144. <https://arxiv.org/abs/2106.01144>
  - 落地：`EmpathyPlanner` 的 ESConv 风格策略选择（question/restatement/self_disclosure/tenderness/affirmation/suggestion）。
- **Rashkin, H., et al. (2019). Towards Empathetic Open-domain Conversation Models.**
  arXiv:1811.00207. <https://arxiv.org/abs/1811.00207>
  - 背景：共情响应建模；本项目不训练模型，只做策略与表达约束。

### 拟人对话与表达质量

- **Zhang, S., et al. (2018). Personalizing Dialogue Agents: I have a dog, do you have pets? (PersonaChat).**
  arXiv:1801.07243. <https://arxiv.org/abs/1801.07243>
  - 落地：`HumanLikenessScorer` 的 personalization 维度；仍以 Persona 证据图为准。
- **Roller, S., et al. (2020). Recipes for building an open-domain chatbot (BlenderBot).**
  arXiv:2004.13637. <https://arxiv.org/abs/2004.13637>
  - 落地：`HumanLikenessScorer` 的长度匹配与参与度维度。
- **Thoppilan, R., et al. (2022). LaMDA: Language Models for Dialog Applications.**
  arXiv:2201.08239. <https://arxiv.org/abs/2201.08239>
  - 背景：对话质量与安全指标；本项目使用离线规则代理，不调用质量模型。
- **Li, J., et al. (2016). A Diversity-Promoting Objective Function for Neural Conversation Models.**
  arXiv:1510.03055. <https://arxiv.org/abs/1510.03055>
  - 落地：`HumanLikenessScorer` 的 distinct_n 与已有 DiversityGate。
- **Sharma, M., et al. (2023). Towards Understanding Sycophancy in Language Models.**
  arXiv:2310.13548. <https://arxiv.org/abs/2310.13548>
  - 落地：`HumanLikenessScorer` 的 sycophancy/performative 惩罚；`StyleAuditor` 标记。
- **Shinn, N., et al. (2023). Reflexion: Language Agents with Verbal Reinforcement Learning.**
  arXiv:2303.11366. <https://arxiv.org/abs/2303.11366>
  - 背景：失败样本回流；本项目以 flag 触发新问题，不保存反思原文。

### 边界

- 情感模拟映射为规则表，输出的是表达策略（tone/pace/acknowledgement），不是用户情感评分。
- “拟人”评分是 AI 输出质量的离线代理，不改变用户画像、不用于评判用户。
- 推理链路只记录结构化节点、投票和哈希；自由文本思维链不进入审计证据。



## v0.5.0：情感动力学与拟真情绪表达

- **Mehrabian, A., & Russell, J. A. (1974). An Approach to Environmental Psychology.** PAD 三维情绪空间。
- **Russell, J. A. (1980). A Circumplex Model of Affect.** Journal of Personality and Social Psychology.
  - 落地：`user_relation/affect.py` 的 `AffectState`（valence/arousal/dominance）与 PAD 八分象限式标签映射。
- **Liu, Y., Li, J., Wang, X., & Zeng, Z. (2023/2024). EmotionIC: Emotional Inertia and Contagion-driven
  Dependency Modelling for Emotion Recognition in Conversation.** arXiv:2303.11117. <https://arxiv.org/abs/2303.11117>
  - 落地：`AffectDynamics` 的惯性（inertia）、用户情绪传染（contagion）与基线衰减（decay）。
- **Gross, J. J. (1998). The Emerging Field of Emotion Regulation: An Integrative Review.**
  - 背景：表达抑制/重评等调节策略；本项目用“向基线衰减 + 表达策略”近似，不声称实现完整调节模型。
- **Picard, R. W. (1997). Affective Computing.** MIT Press.
  - 背景：情感计算；本项目只建模 AI 自身表达状态，不推断或评分用户情感。
- **Zhou, H., et al. (2017). Emotional Chatting Machine: Emotional Conversation Generation with Internal
  and External Memory.** arXiv:1704.01074. <https://arxiv.org/abs/1704.01074>
  - 背景：内部/外部记忆驱动的情绪生成；本项目用连续状态 + 事件记录替代。
- **CPM-MultiAgent (2026). A CPM-Grounded Appraisal Framework for Simulating Dynamic Patient Emotional
  Evolution in Healthcare Dialogue.** arXiv:2607.07824. <https://arxiv.org/abs/2607.07824>
  - 参考：CPM 评价驱动的情绪演化；本项目将评价做成一维向量输入，不模拟患者。
- **How Affect Propagates among LLM Agents: Emergent Emotional Contagion in Crowd Simulation.**
  arXiv:2607.25140. <https://arxiv.org/abs/2607.25140>
  - 参考：LLM 间情绪传染；本项目只做单实例的 user→AI 传染参数，不涉及群体。

### 边界

- 情感状态是 AI 的表达状态，不是对用户情绪的判定；不存储用户情绪原文。
- 惯性/衰减/漂移是启发式参数，不是生理模型；可控种子保证可复现。
- 固定开局句的多样性只来自有限候选池与回合变体，未引入随机生成模型。



## v0.6.0：可学习的情感表达与好奇心

- **Sharma, M., et al. (2023). Towards Understanding Sycophancy in Language Models.** arXiv:2310.13548
  - 落地：反馈信号 disliked/corrected 会降低对应措辞权重，避免谄媚式开场。
- **Greshake, K., et al. (2023). Not what you've signed up for: Indirect Prompt Injection.** arXiv:2302.12173
  - 落地：好奇心查到的定义同样过 `InjectionGuard` 才会入库。
- **OWASP LLM01:2025 Prompt Injection.** <https://genai.owasp.org/llmrisk/llm01-prompt-injection/>
  - 落地：`emotion.lexicon.learned` 只收非空、有出处、有许可、无注入的定义。
- **Wikipedia REST API (CC BY-SA 4.0).** <https://www.mediawiki.org/wiki/API:REST_API>
  - 落地：`retrieval/real_sources/web_lookup.py` 的可选真实查询（需显式注入，CI 不用）。
- **EmotionIC（arXiv:2303.11117）** 与 **PAD（Mehrabian & Russell 1974）**：v0.5.0 已有，本版本在其上
  增加过渡混合（relief/disappointment 等）与滚动心境。

### 边界

- 好奇心只在用户明确问“X 是什么/解释一下/不懂”或显式传 terms 时触发，不主动猜词。
- 查到的定义只作为该词条的解释入库，不自动改情感参数或预算。
- 反馈调权只影响措辞权重与表达风格参数，不改治理门、上限或安全边界。

## 6. 落地边界

- 上述项目只作为设计依据；本项目**不复制其代码**，未引入其 SDK 依赖。
- 注入检测为规则/结构化检查，不声称覆盖语义级攻击；高风险路径仍需 T1/T2 治理门与形式化义务。
- 透明日志目前是**单实例** RFC 6962 树；跨实例联邦证明需要额外的 STH 交换与费率/准入政策（未在本版本实现）。
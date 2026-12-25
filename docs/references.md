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

## 6. 落地边界

- 上述项目只作为设计依据；本项目**不复制其代码**，未引入其 SDK 依赖。
- 注入检测为规则/结构化检查，不声称覆盖语义级攻击；高风险路径仍需 T1/T2 治理门与形式化义务。
- 透明日志目前是**单实例** RFC 6962 树；跨实例联邦证明需要额外的 STH 交换与费率/准入政策（未在本版本实现）。

# AGH-CGK 项目记忆

- 仓库：https://github.com/Gray2006/AGH-CGK（独立 public，不是 fork）
- 契约：Gray2006/AGH#1 已合并，`GOVERNANCE_CONTRACT.md` 在主库 main；版本 `agh-governance-contract/1.0`
- 依赖锁定：`agh-gestalt @ git+https://github.com/Gray2006/AGH.git@36ec0da031c5819fe207cd9bfa8265a99c68868d`（v5.14.0 tag）
- 结构：src/agh_cgk/{events,ledger_adapter,questions,retrieval,memory,reasoning,skills,leases,governance,global_ledger,user_relation,distill,adapters}, loop.py, relation.py, audit_bridge.py
- 测试：129 项（unit/contract/replay/tamper/budget/governance/e2e_mock），零真实 Token；CI（3.12/3.13 + Windows）全绿
- 关键约束：所有 AGH import 只在 adapters/agh_adapter.py；预算 purpose 编码在 owner 字符串；分用途上限冻结，不自动追加；T2 需 human/formal；事件签名 HMAC（AGH KeyRing）
- 踩坑记录：
  - AGH 内部随机 lease_id 会让重放摘要漂移 → 事件里用确定性 public_id
  - GovernanceMachine 只在 transition 时查 frozen 层，不能每次 decide 重置为 frozen=None（要先保存再重建）
  - EvidenceSigner 验签不能每次新 EnvelopeVerifier（防重放窗口），改成无状态验签 + EvidenceLedger 防重复 id
  - AGH 3.8.0 已安装版与本地 5.14.0 公开面文件逐字节一致，CI 用 git commit 锁定
  - 真实测试切到 pip 安装 v5.14.0 后 AGH 版本断言不要写死 major
- 已知限制：HMAC 共享密钥；本地哈希链不防整份日志截断；AGH 主库 main 既有 CI 失败（gen_v3.py E501，非本次引入）；QQ/LLM/检索为 mock

## 2026-12-24 P0–P4 优化与实战化

- 新模块：adapters/llm_real（OpenAI-compatible + Anthropic messages，`CGK_REAL_LLM=1` 启用）、ledger_adapter/estimator.py、retrieval/real_sources、adapters/frameworks、audit_bundle.py、insights/、formal/、federation/、adapters/qq_bridge.py、distill 实验脚本。
- 真实实跑：open-design 中转 deepseek-v4.1-flash，3/3 学习闭环 + 3/3 用户关系闭环成功（事件 36/次，replay_mismatches=[]，verdicts 均为 SUPPORTED/REFUTED），报告在 docs/reports/。中转网络不稳（TLS 握手超时），需要 timeout 90s + 重试 6 次才稳。
- 吞吐基准：内存 200 事件 2381 events/s p99 0.9ms；落盘 100 事件 1690/s p99 2.4ms；多样性缓存 2000 次命中 1999。
- 蒸馏 mock 实验：学生 36 vs 教师 59 tokens → -38.98%，多样性通过。
- 测试 182 项，ruff 全绿，CI 绿（3.12/3.13 + Windows）。
- 预算校准：冷启动值已按真实样本重标定（execution 180 tokens），3 次真实运行 median_abs_deviation 0.20/0.26/0.02，全部 <30%；estimate 可 save/load 持久化。真实中转不返回计费 cost_usd=0。

## 2026-12-25 v0.3.0 论文/项目驱动迭代

- 版本统一 0.3.0（pyproject / __init__ / CHANGELOG / docs/versioning.md），新增 tests/contract/test_version.py 校验；标签 v0.1.0 / v0.2.0 / v0.3.0。
- conformal 预算区间（Angelopoulos & Bates 2023）：BudgetEstimator.conformal_interval / conformal_estimate。
- RFC 6962 透明日志（域分离哈希、audit path、consistency proof、STH）：federation/rfc6962.py，size 1..16 全组合测试。
- 间接 prompt injection 防护（OWASP LLM01、Greshake 2023、Instruction Hierarchy、CaMeL）：retrieval/injection.py + loop 准入拒收。
- 租约能力衰减（Macaroons/Biscuit 风格）：leases/attenuate.py + UpdateLeaseManager.attenuate，只缩不放。
- Distinct-n（Li 2016）+ 签名密钥轮换（rotate_signing_key）。
- 测试 229 项，零真实 Token；文档 docs/references.md、docs/versioning.md、docs/phase3_acceptance.md。

## 2026-12-25 v0.3.1 优化与修 bug

- 版本规则更新：优化/修 bug 只动 z（patch），y 保留，x 只在重大革命性突破时变。
- 增量重放：EventStore 维护 _state，append/check_recorded_digests 不再全量 reduce。
- RealLLM 重试参数走环境变量；propose_and_verify 恢复 llm_purpose。
- prompt_injection.blocked 事件；EventStore.export 输出 v2 审计包并带链头锚点。
- QQ 非文本消息拒绝（message_type）；EventStore.rotate_file 日志轮转。
- 测试 235 项，标签 v0.3.1，CI 绿。

## 2026-12-25 v0.4.0 文献驱动：逻辑思维链路、情感模拟与拟人对话

- reasoning/chain.py：ThoughtTree（分支/评分/剪枝/最优路径，checkpoint 哈希）、StepVerifier、self_consistency、apply_rules（前向推理 trace）、LeastToMost、react_trace。
- user_relation/emotion.py：Appraisal（OCC/Scherer 维度）→ 情绪标签 + ExpressionPolicy；EmpathyPlanner（ESConv 策略）；DialoguePlanner（结构化对话动作）。
- user_relation/style.py：HumanLikenessScorer（distinct-n/长度/个性化/参与度/反谄媚惩罚，离线代理）。
- 新增事件 emotion.appraised、dialogue.planned；RelationLayer.appraise_and_plan 写入。
- 文档 docs/references.md 增 v0.4 文献索引；docs/phase4_acceptance.md 验收；测试 247 项。
- 边界：不审计自由文本 CoT；情感只输出表达策略不评判用户；拟人评分是 AI 输出质量离线代理。

## 2026-12-25 v0.4.1 优化与去 AI 味

- 学习闭环去重：run_mock_learning_cycle 委托 run_learning_cycle（budget_units/wall_ms/usd 参数化）。
- renderer 重写：去 AI 套话（EN/ZH）、更丰富情绪标签（joy/sadness/anger/guilt/curiosity/satisfaction/gratitude）、可选 acknowledgement、节奏收紧；边界检查在 humanize 前。
- RelationLayer.express()：本地 appraisal->plan->render，不调用 LLM，不额外耗 Token，仅 rendering 租约。
- 测试 254 项；版本 0.4.1。

## 2026-12-25 v0.4.2 对话入口与场景示例

- 新增 RelationLayer.respond()：一次调用完成可选 appraisal→plan→render→style audit，本地确定性、无 LLM 调用、不额外耗 Token。
- 修复中文共情开场（听着就沉/说得在理/懂），不再破坏中文大小写；去套话后首字母自动大写。
- 新增 examples/relation_scenarios.py（6 个离线对话/情感场景）与 runner 测试。
- 新增 docs/dialogue_emotion_examples.md（真实运行输出，中文说明）。
- 测试 261 项；版本 0.4.2。

## 2026-12-25 v0.5.0 情感动力学（更拟真、不固定句式）

- 文献：PAD（Mehrabian & Russell 1974）、Russell 1980 环形模型、EmotionIC（arXiv:2303.11117）惯性/传染、Gross 1998 调节、Picard 1997、ECM 2017、CPM-MultiAgent 2026、情绪传染 2026。
- user_relation/affect.py：AffectState(valence/arousal/dominance/uncertainty)、PersonaAffect(惯性/传染/衰减/漂移)、AffectDynamics.step 状态递进、PAD 标签映射（dominance 区分 anger/concern/sadness）。
- RelationLayer.respond()/express() 每回合推进 affect 并写 emotion.state 事件；重复坏消息从 sadness→concerned，valence 继续变负；好新闻把状态拉回 joy。
- renderer acknowledgement 开场句扩成多候选，按语言/语气/回合变体轮换，不再固定一句。
- 全部本地确定性（可选 seed）；无额外 LLM 调用/Token；边界检查仍在润色之前。
- 测试 270 项；示例新增 multi_turn；docs/references.md、docs/dialogue_emotion_examples.md 已更新。

## 2026-12-25 v0.6.0 学习型语气、反馈、好奇心、多维度情绪

- user_relation/voice.py：VoiceLearner 短语库（acknowledge/soften/pivot/close/self_disclose，中英）+ 权重；pick 避免最近重复、可种子；feedback(accepted/liked/corrected/disliked/ignored, note) 调权并改 verbosity/warmth/directness；save/load。
- user_relation/curiosity.py：GapDetector（X是什么/解释一下/不懂）、LearnedLexicon（含出处与中文种子词）、CuriosityExplorer（非空/有许可/无注入才收）；retrieval/real_sources/web_lookup.py 可选维基查询。
- RelationLayer.feedback() -> dialogue.feedback 事件；curious_lookup() 走 exploration 预留，写 emotion.lexicon.learned/rejected。
- affect.py：blend（relief/disappointment/frustration/anticipation/tenderness/gratitude）+ rolling mood；respond 的 affect 字典现为 {state, blend, mood,...}。
- respond/express 用学到的开场/收尾（voice 字段），tests 284 项。

## 2026-12-25 v0.6.1 接入对话与学习闭环

- RelationLayer.converse(user_message, reply_text=None)：推断情绪(infer_appraisal) -> 可查不懂词(exploration 预算) -> 本地回复或 reply_with_llm。
- reply_with_llm：ctx.llm 在带当前情绪状态/语气偏好的 system prompt 下写语义，走 execution 预算、记 tokens 与 system_prompt_hash。
- feedback() 推动 affect（liked/accepted 提 valence，corrected/disliked 降 valence 升 arousal）。
- persist_state/load_state 保存与恢复 voice/lexicon/affect；ctx.call_llm 与 MockLLM 支持 system。
- infer_appraisal 在 user_relation/emotion.py；测试 291 项；版本 0.6.1。

## 2026-12-25 v0.7.0 对话中学习词汇

- VoiceLearner.observe_user_text / learn_from_user_text / learn_phrase：从用户消息吸收短表达（语气词、短句）进 learned_phrases 并有权重。
- VoiceLearner.composition：词干+尾巴+语气词现场组合开场；respond 每三轮混用组合式，不重复固定句。
- RelationLayer.converse 调用 learn_from_user_text，结果含 adopted_phrases。
- 参考了 G:\DeepSeek\工作区\神经网络 的 say_check/style_learn/say_check 思路（复述率、开头字、句尾标点、固定开场词自查），但未直接复制代码。
- 测试 296 项；版本 0.7.0。

## 2026-12-25 v0.8.0 口语化、质量自查、情绪传染

- user_relation/quality.py：echo_rate（是否接住问句）、overlap_with_previous（是否复读）、DialogueQualityChecker（off_topic/repeat/long/repetitive_opener/ai_tell 告警，仅告警不拦截）。
- HumanLikenessScorer 支持 query/previous，计入 echo/overlap 扣分。
- VoiceLearner.composition 改为口语化（词干+尾巴+语气词+起手词，不叠加）；respond 每隔一轮混用；learn_from_dialogue 增加语义短句与意图词（谢谢/辛苦了/太离谱等）。
- renderer._colloquialize：因此→所以、是否→是不是、尽快→赶紧 等；去掉好的/收到了 式开头。
- infer_user_valence + converse 情绪传染；respond/reply_with_llm 接受 user_valence。
- 测试 314 项；版本 0.8.0。
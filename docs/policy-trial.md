# 生成策略自主迭代：离线候选验收与显式回退（开发草稿）

表达策略可以在固定的、有限的 `DialogueGenerationPolicy` 参数范围内提出候选。**候选不是已上线的策略**：将它放到宿主指定的合成会话和固定模型设置下单独测试，复用现有比较器和文字约束，合格后也仍须宿主独立审查并明确批准。不会因为模型说自己“学会了”或自动分数更高，就自行修改线上策略。框架不会自行改写源代码或训练模型权重。

## 最小接入流程

1. 宿主保留当前配置，在隔离的、无个人聊天记录的合成场景中跑当前策略和候选策略。两份记录必须完整、逐轮输入与会话对齐。同一模型、应用代码与固定设置指纹由可信宿主记录；设置包含模型后端、嵌入模型、seed、上下文与输出上限、初始 profile 等，策略快照单独绑定。模型仅可建议有限配置，不提供测试规则、凭证或批准。
2. `PolicyRun` 绑定完整合成 JSONL、明确的策略快照及 `TrialIdentity`；`review_trial` 重算，不信任模型自报的得分。至少8轮、2个会话、3个不同轮号上的独立场景（覆盖两个会话），包含原样复述和零调用控制。严格检查策略温度请求是否实际转发；不支持的适配器或根本未触发采样的试验不能据此批准采样参数变更。固定的宿主成本门槛不高于基线105%、总调用不增加，原样复述/零调用必须通过；任何新增字面失败、警告（含转移到其他轮）、语义剩余重复、诊断计数退步或空回复均阻止。还要求至少一项实际节约或可观察改进。不同模型、代码或设置拒绝直接做策略因果比较。
3. 返回的 `evidence_digest` 绑定两份证据、身份、策略、规则、报告与门槛；**不是签名或访问控制凭证**。只有可信宿主代码独立审查后才可向 `approve_trial` 传入确定批准的摘要。它重新计算门槛与摘要，拒绝旧审批、被替换的规则、改变的配置或不合格的候选。不要将模型的输出或普通用户对话直接接到这个批准入口。该库不负责宿主的认证/审批 UI 或签名存储。正式技能更新继续由现有 `SkillGraph` 和治理/租约管理；此处不新造第二套技能库。
4. 通过后只生成一个无副作用的 `PolicyChange`，其中保留来源配置和目标配置。宿主可在会话间隙显式采用或还原；当前策略不匹配即拒绝，防止陈旧更新。宿主若需要跨进程恢复，由自身可信配置存储保留两套快照和批准记录。这里不新增跨会话私聊记录、常驻依赖、实时评分或每轮模型调用。

```python
from agh_cgk.insights.policy_trial import approve_trial, review_trial

# baseline/candidate: trusted host PolicyRun objects; rules: host-owned CaseRule tuple.
report = review_trial(baseline, candidate, rules)
# report only identifies eligibility. A real separate host review must occur here.
# Once the host explicitly approves this exact report, its trusted handler can:
change = approve_trial(baseline, candidate, rules, approved_evidence_digest=host_approved_digest)
chat.generation_policy = change.apply(chat.generation_policy)
# Explicit rollback after assessment; stale active policy is rejected.
chat.generation_policy = change.rollback(chat.generation_policy)
```

The host must keep these functions out of untrusted model tool access. They are ordinary Python functions, not a sandbox against malicious code in the same process. Hashes detect inconsistent or stale evidence but cannot prove that a provider actually used a given model or setting. The report excludes raw query/reply strings; it only assesses the supplied synthetic fixture and never claims human quality or subjective emotion.

## 真实 3B 小范围策略试验

基线为已修复求助切换的动态采样组，候选仅关闭动态采样，仍保留经济控制。两组均为 Qwen2.5 3B、前2个会话16轮，seed=42，6 CPU线程，64输出Token，固定同一模型、嵌入缓存与应用源码（详细指纹见[宿主实测记录](evaluation/policy-trial-provenance.json)）。仅本地推理，不消耗云端API额度。

| 指标 | 动态采样基线 | 经济候选 |
| --- | ---: | ---: |
| 模型调用 | 16 | 15 |
| 输入 Token | 1596 | 1430 |
| 输出 Token | 356 | 301 |
| 总计 | 1952 | 1731 (-11.32%) |
| 警告轮次 | 1 | 0 |
| 文字约束（8条覆盖） | 7/8 | 8/8 |
| 原样复述 | 正确，零调用 | 正确，零调用 |

固定门槛均通过，`eligible_for_host_review=true`，**尚未批准或采用为默认策略**。第4轮从“那真是太好了，我们现在聊点别的吧。”变为“那真是太好了，有什么让你感到释然的吗？”，能够回应转折，但仍是较通用的表达；第16轮仍有空泛评价和追问。本轮只覆盖8项场景约束，无法替代完整40轮测试、不同模型对照或独立自然度评审。完整40轮复测另见下。真实日志：[基线](evaluation/practical-intent-adaptive-16.jsonl)、[经济候选](evaluation/policy-trial-economy-16.jsonl)，[纯离线验收报告](evaluation/policy-trial-review.json)。


## 完整40轮独立复测

同一模型和应用源码，新的独立5会话全量试验；两组均为4 CPU线程（因此不把16轮和40轮成本直接混比），其余设置一致。独立[40轮宿主指纹](evaluation/policy-trial-provenance-40.json)。

| 指标 | 动态采样基线 | 经济候选 |
| --- | ---: | ---: |
| 模型调用 | 40 | 40 |
| 输入 Token | 3771 | 3826 |
| 输出 Token | 978 | 931 |
| 总计 | 4749 | 4757 (+0.17%) |
| 警告轮次 | 1 | 0 |
| 场景文字约束（全量15项） | 12/15 | 15/15 |
| 原样复述 | 正确，零调用 | 正确，零调用 |

所有独立门槛通过，未出现新增规则或检测到的诊断退步，允许宿主审查；仍未批准、未修改正式默认值。16轮节省11.32%的结果不能外推到全量40轮，完整候选成本基本持平。第39轮演讲请求从“准备一些应对突发情况的简短应对语”变为“准备一些简短的开场白和结尾语”，更贴近该实际任务。但第34轮“偶尔觉得很孤单，但同时也挺享受自己的时间”仍只回答独处的好处，文字规则因为“独处”和“时间”等表达而通过；不应把15/15当作完整理解或真人质量。第16轮平静纠正同样还有泛泛劝导，需另修。获准审查不代表获准发布。日志：[动态采样40轮](evaluation/policy-trial-adaptive-40.jsonl)、[经济40轮](evaluation/policy-trial-economy-40.jsonl)，[完整验收报告](evaluation/policy-trial-review-40.json)。

## 在无模型环境中复验

```bash
python examples/review_generation_trial.py \
  docs/evaluation/practical-intent-adaptive-16.jsonl \
  docs/evaluation/policy-trial-economy-16.jsonl \
  --baseline-manifest docs/evaluation/policy-trial-adaptive-manifest.json \
  --candidate-manifest docs/evaluation/policy-trial-economy-manifest.json \
  --sessions 2
```

命令只读取合成日志、宿主记录的完整配置快照和固定规则，不访问模型或网络，不执行自动发布。日志内容按 LF 换行规范化后校验 SHA-256。指纹中的代码文件、嵌入文件采用各文件 SHA-256，字典按 UTF-8、键排序、无空白分隔符的 JSON 序列化再 SHA-256；模型单文件为实际权重 SHA-256。模型权重不包含在项目中。结果可作为宿主独立审查的一个输入，即使通过也不能证明真实用户会认为语言更人性化。


全量40轮复验：

```bash
python examples/review_generation_trial.py \
  docs/evaluation/policy-trial-adaptive-40.jsonl \
  docs/evaluation/policy-trial-economy-40.jsonl \
  --baseline-manifest docs/evaluation/policy-trial-adaptive-40-manifest.json \
  --candidate-manifest docs/evaluation/policy-trial-economy-40-manifest.json \
  --sessions 5
```

对第16轮发现的明确平静纠正问题，另见 [平静纠正复测](calm-correction.md)。历史策略报告不因后续诊断更严格而重算或替换。

对报告中第34轮“孤单且享受独处”的验收盲点，另建了[混合感受的独立验收](mixed-affect-holdout.md)。三种候选未达到完整门槛，未启用；历史报告不重写。

# 场景化情绪表达与语言学习

AGH-CGK v0.10.0 为接入模型增加独立的情绪表达策略层。情绪线索是沟通提示，不表示对用户的诊断，也不代表 AI 有主观感受。

## 接入方式

沿用现有 RelationLayer。小模型可选 focused_context，保留语境所需的资料并减少旧话题影响：

    from agh_cgk.relation import RelationLayer
    chat = RelationLayer(ctx, focused_context=True)
    result = chat.converse(user_message="我准备了很久，结果没通过面试，有点失落。")
    print(result["text"], result["expression_plan"], result["expression_warnings"])

默认也启用新版情绪策略；focused_context 是可选的短提示模式。直接提供 reply_text 的低层入口不会替调用方重新生成内容。显式逐字复述、直截了当的请求、事实敏感文本不因情绪表达优化而篡改。

## 自主学习的闭环

- 在当前消息中识别焦虑、失落/委屈、愤怒、疲惫、喜悦、释然与混合感受；尽量忽略引文、否定、第三方情绪和释义问题。
- 在有限策略集合选择适合的表达方向：回应具体细节、承认情绪空间、认可已知的努力、分享进展或给出可选择的行动。策略是生成指引，不是预置句子库。实用问题仍需先解决问题。
- 对生硬命令、空泛安慰、违反仅倾诉请求的建议及机械情绪模仿发出质量警告。纯表达首稿最多重试一次，不能改写有事实锚点的答案；失败时记录 emotion_fallback，不将该退路计为成功的自然表达。
- chat.feedback(result["response_id"], "liked") 或用户明确的表达评价可奖励实际使用的策略；纠正/不喜欢会降低评分，避免连着使用同一表达方向。未修复的高精度表达问题可自主降权；没有真实正向反馈时，不把模型自评当成成功奖励。每种策略的分数限定于 −4 到 4。
- “以后说话别那么直白，温柔一点”调整持久的沟通偏好；“这次直接说重点”只影响本轮。偏好改变走既有治理门、预算、签名事件和回滚流程。
- 结束前调用 persist_state，跨进程 load_state 恢复已学习的有限策略分数和最近回复 ID 的归因。个人档案不包含完整聊天原文，需按用户隔离并限制访问；私密模式不记忆或更新策略。

实际输出中的 expression_plan 是本轮选用策略而非对用户情绪的判断；expression_warnings 是启发式风险提示，不是语言质量的完整度量。本系统不会自行训练权重、改写源代码、扩展权限或调用未授权的外部模型。

## 验证

    python -m pytest tests/unit/test_expression_learning.py
    python -m pytest
    ruff check .
    ruff format --check .

真实模型对照使用本地 GGUF 和合成对话；可复跑：

    python examples/emotional_eval.py /path/to/qwen.gguf

liked / corrected 在合成实验中是固定的宿主反馈刺激，用于验证学习路径，不代表真实用户质量评分。

## 真实模型实测结果

2026-12-26，使用同一份 Qwen2.5-0.5B-Instruct Q4_K_M GGUF（SHA-256 74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db）、llama-cpp-python 0.3.16、CPU 单线程、4096 上下文、ChatML、温度 0、seed 42，最多生成 64 tokens。基线为 8e7d90a；新版本为 v0.10.0 源码。两组使用相同的聚焦模式、独立的个人档案、16 条合成消息及三次固定反馈，在第 8 轮保存并重启。数据不包含用户私人对话。

| 指标 | [基线原始记录](evaluation/emotional-baseline.jsonl) | [v0.10.0 原始记录](evaluation/emotional-v0100.jsonl) |
| --- | ---: | ---: |
| 消息轮数 | 16 | 16 |
| 高精度表达问题命中轮数（排除直接与逐字请求，分母 14） | 4 | 1 |
| 成功通过规则检查的情绪表达重试 | 不适用 | 4 |
| 未能生成合格表达、使用安全退路 | 不适用 | 2 |
| 逐字时间信息保持 | 是 | 是 |

同一个离线规则检查器（expression_scene 与 expression_issues）复查两组最终回复；它只覆盖明确的说教、命令式语言、机械模仿等风险，不是独立人类自然度评分。失败退路计入表中，不能当作自然表达成功。比如基线第 1 轮在用户明确只想倾诉时给出长篇激励和建议；新版未把这类首稿当作合格输出，使用安全退路。第 10 轮的机械自我情绪模仿经过重新生成被替换，而明确要求逐字复述的第 16 轮两组均保留了原时间信息。

合成反馈后观察到 anger.cause 降至 −2，anxiety.uncertainty 升至 +2；两次表达纠错未能成功时，对原策略自主降权（hurt.detail 和 fatigue.load 均为 −1）。第 8 轮重启后分数和温柔偏好保持。该结果验证了记录、选择、反馈、自主质量降权及恢复的机制，不表示模型参数被重新训练。最终仍有一轮无依据的乐观保证被标记；也存在漏答、泛泛安慰和语境理解偏差，值得使用更强模型与独立人工标注集继续评估。

本地 Python 3.11.18 和 3.12.16 各 **481 项**离线测试通过；相对 PR #3 的 454 项新增 27 项。安装元数据与包版本均为 0.10.0，Ruff lint 和全库格式检查通过。

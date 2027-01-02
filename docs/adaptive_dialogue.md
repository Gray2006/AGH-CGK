# 接入会学习的多轮对话

新版技能启用、评估和迁移说明见[从证据到下一轮对话](learning_v09.md)。

## 先跑离线样例

从项目根目录执行。需要 Python 3.11 以上、Git 和安装依赖的网络访问。安装完成后，默认演示与测试均可离线运行。

    python -m venv .venv
    source .venv/bin/activate
    python -m pip install -e ".[dev]"
    python examples/adaptive_chat.py
    python -m pytest -q

Windows PowerShell 可用 .\.venv\Scripts\Activate.ps1 激活环境。演示中的模型草稿是事先写好的，适合检查处理过程。用真实模型评估自然度时，建议连续聊同一件事，改变一次需求，然后看下一轮有没有跟上。

## 接入已有模型

每个用户分别创建一个 CGKContext 和一个 RelationLayer，串行处理同一人的消息。下面的 chat 在同一进程中复用。配置好的模型对象需要提供 complete(prompt, *, max_tokens, system) 方法。

    from agh_cgk.adapters.agh_adapter import BudgetVector
    from agh_cgk.adapters.llm_real import RealLLM
    from agh_cgk.loop import CGKContext
    from agh_cgk.relation import RelationLayer

    ctx = CGKContext(
        llm=RealLLM.from_env(),
        budget=BudgetVector(compute_units=50000, wall_ms=300000, usd=10),
    )
    chat = RelationLayer(ctx)
    chat.load_state(".tmp/alice.json")
    result = chat.converse(user_message="我最近分不清是委屈还是失望。")
    print(result["text"], result["strategy"], result["curiosity_questions"])
    chat.persist_state(".tmp/alice.json")

直接构造 RealLLM 会使用配置的服务，可能产生费用。真实模型按输入字节数加输出上限保守预留计算预算，原来的小型演示预算可能无法覆盖单次调用。预算按进程内的 CGKContext 计量。若服务收费，按服务价格设置 CGK_LLM_USD_PER_1K，未配置时模型美元计价为零。没有服务端硬限额保证。

也可以通过命令行试用。下面假定本地 Ollama 服务正在运行，且已有相应模型。切换到官方 DeepSeek 时使用 `CGK_LLM_BACKEND=deepseek`，在宿主的安全环境变量中提供 `DEEPSEEK_API_KEY`，不要写入代码或聊天记录。依据 [DeepSeek 当前官方 API](https://api-docs.deepseek.com/)，默认模型为 `deepseek-flash`、默认 `CGK_DEEPSEEK_THINKING=disabled`，用于减少普通对话的推理 Token；复杂研究的独立模型上下文可显式设置 `CGK_DEEPSEEK_THINKING=enabled`。`auto` 交给提供商选择。官方停用的 `deepseek-chat` / `deepseek-reasoner` 旧名称在官方域名下分别迁移为 Flash 的非思考／思考模式；自定义兼容代理保留原模型名称及能力配置。

    export CGK_REAL_LLM=1
    export CGK_LLM_BACKEND=ollama
    export CGK_LLM_MODEL=qwen2.5:7b
    python examples/adaptive_chat.py --chat --state .tmp/alice.json --single-pass

小模型可选加 --focused-context，减少旧话题和提示格式干扰；默认标准模式不变。命令行支持 /like、/dislike 太长了，以后直接点、/undo 和 /quit。不传 --state 就只保留本次会话的学习状态。

## 对话中的变化

- 一轮只推进一次情绪状态。对否定、程度、转折和释义问题分别处理。把预估情绪当作语气提示，不能据此诊断用户。
- 当用户只想倾诉时，优先回应细节或留出空间。当用户明确要办法时，优先给行动、原因或例子。模型会收到最多三轮截短的历史，用户每轮最多 180 字符、回答最多 240 字符。历史与检索资料用不可信数据区块传递，不拼入系统指令。
- 检测最近三轮的内容重合、开头、结尾及若干中文句式。普通回复最多多调用一次模型。候选只有在通过边界、数字、部分否定词、日期、单位、词汇重合与质量检查后才替换首稿。它们是启发式检查，不能保证语义完全一致。若需要严格保留内容，可传 style="verbatim"。禁止额外调用可传 retry_repetition=False 或使用 --single-pass。
- result["revision"] 显示改写是否采用、跳过或失败。llm_tokens 合计两次成功调用的用量。普通改写失败时保留首稿并提供质量提示；若首稿只是逐字或近逐字复述用户消息，则最多尝试一次重新回答，仍失败时明确表示未生成有效回复。逐字复制请求不受该纠错规则影响。传入 reply_text 只会本地处理用户提供的回答，不会重新生成核心事实。
- 不含模型的低层调用 respond 和 express 不进行自动查阅。converse 会处理自然语言反馈、用语和语境。

## 学习边界与纠错

- “我说的「没电」就是好累”只在本用户的词义映射中生效。支持有限情绪词与“又怕又期待”“有点不安，但也期待”等组合。明确询问已教过的个人用语时，从已验证的偏好记录直接回忆；明确要求回忆却无记录时不编造。再次定义会覆盖旧含义。最多保留 24 个别称。
- 连续出现口语或正式用语时，逐渐调整措辞提示。“以后简短点”“以后别总反问我”能设置偏好。“这次简短点”只交给当轮模型处理。
- “你又在重复套话”等明确反馈会关联上一轮。宿主也可调用 chat.feedback(result["response_id"], "corrected", note="太短，以后详细点")。未知回复 ID 会跳过。最近 64 条回复保留策略归因，最近 128 个评分 ID 去重。每个回复用唯一 ID。
- 每种情境单独维护策略分数，范围为 −4 到 4。喜欢加 2，接受加 1，纠正或不喜欢减 2，忽略不计分。实际输出重复会降低该策略的分数。下一轮同情境优先选较高分且未连续使用的策略。没有显式认可时，不把单纯使用次数当成成功。
- 变更经过偏好范围检查、治理门、更新预算和限于 prompt 的租约，签名记录前后摘要。chat.rollback_learning() 最多逐次回退最近五次偏好或策略更新。撤销不会清除事件、已消耗预算、查阅词典或情绪状态。系统不训练模型参数，也不会自动修改源码、权限和预算。
- 保存采用临时文件加原子替换。状态包含个人别称、偏好、短语、反馈 ID、检查点、词典和情绪数值，不保存整段聊天。它是未加密的本地文件，请按用户隔离并限制读写，不加载陌生人提供的文件。只有显式配置的检索器和模型能访问外部服务。私密场景可使用 PrivacyPolicy(AuditMode.PRIVACY_ONLY) 禁用会话自动学习、自动查阅和历史拼接。当前输入仍会发往已配置的模型。

## 自主查阅

系统在收到新消息时按规则发现生词或相关概念。比如“写代码太投入，忘了时间”会产生关于“心流”的内部问题。查到的词义是供模型参考的材料，不强制向用户提问。当前版本不在后台持续运行。

默认词典规模有限。联网查阅可通过下面的代码显式启用。建议只允许业务需要的公开主题。命令行等价选项为 --wiki 光环效应 --wiki 心流。

    from agh_cgk.retrieval.real_sources.web_lookup import WebSearchLookup

    wiki = WebSearchLookup(allowed_terms=frozenset({"光环效应", "心流"}), timeout_s=5)
    chat.curiosity.lookup = wiki

直接将 chat.curiosity.lookup 设为 wiki 时，系统还会按适配器声明的 timeout_s 预留查询时间。使用自定义适配器时，请自行限制网络超时并在可调用对象的 timeout_s 属性中声明。只把抽取的短词交给检索器，敏感词筛查可能遗漏，所以联网环境建议设置 allowed_terms。查询的词和来源会进入签名账本。单轮使用 learn_unknown=False 可关闭新查阅，已入库的参考仍可复用。

每轮最多自动查一个词。查询前预留 exploration 预算。校验出处、许可标记、置信度范围与注入模式，验签后写入本地词典。命中已学词不重复收费，未命中或拒绝后接下来四轮不自动重试。可从 result["references"] 查看模型收到的来源和许可。展示或转载百科内容时请保留出处和许可。签名能追溯材料来源，无法证明来源中的事实正确。

## 聚焦模式下的短对话

设置 `RelationLayer(..., focused_context=True)` 后，短纠正、与他人偏好的对比和省略练习对象的追问可以引用近期用户描述。历史内容继续作为不受信任的参考数据。明确换话题时不沿用上一项练习。普通中文闲聊优先简短接话，明确要求展开、逐字输出和密集任务保留原有策略。

明确请求复述刚才说的话时，优先在本地引用最近保留的用户原话，不调用模型猜测。没有记录、隐私模式或记录达到 180 字符缓存边界时，会请用户重述。此能力只处理紧邻的原话复述，不能概括多个历史事件。

真实模型适配器通过 `last_usage().truncated` 报告服务端的输出长度限制。对话结果中的 `output_truncated=True` 表示所用模型回复触及上限。调用端可提示内容不完整，不应将其视为已完成的操作步骤。不会因此自动增加输出上限或额外发起续写。服务端未提供结束原因时，无法凭此字段保证文本完整。

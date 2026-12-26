# 从证据到下一轮对话

## 运行示例

在项目根目录安装开发依赖后，运行 `python examples/learn_and_apply.py`。示例提供两条合成资料，检查模型收到的提示是否包含启用的技能。输出文本由规则模型预设。演示不需要联网或模型密钥。

## 自主查阅和任务学习

日常消息经 `RelationLayer.converse` 触发词义查阅，每轮最多查一个词。普通情绪描述只用于寻找可能有用的参考。词义冲突时暂不采纳。如果用户明确要求重查已经学过的词，先移除有争议的旧参考，再按预算重新查阅。查询失败时旧定义也不会继续参与回答。

需要查阅业务资料时，宿主把明确的问题和检索器交给 `LearningLoop`。同一个用户会话复用一个上下文。检索器可以是 [LocalCorpusRetriever](../src/agh_cgk/retrieval/real_sources/sources.py)。每条 JSONL 记录应提供 uri、type、content、claim、license。默认 type 为 local。

```python
from pathlib import Path

from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.retrieval.real_sources.sources import LocalCorpusRetriever

ctx = CGKContext()
loop = LearningLoop(ctx, retriever=LocalCorpusRetriever(Path("knowledge.jsonl")))
result = loop.run_learning_cycle(question="队列按什么顺序处理元素？", query="队列", skill_id="skill:队列")
print(result)
```

- 空任务返回 idle。没有资料或结论有争议时不写正式记忆，返回后续问题编号。通过 `ctx.questions.get` 获取待核查问题，宿主决定下一次何时执行。不会自行启动常驻进程。
- 默认要求至少两个不同来源 URI 支持同一条完全相同的 claim。重复内容会去重。不同 URI 可能转载同一份资料，接入方仍需选择可靠来源。多条不同结论暂缓，避免自动选错。
- 显式启用 `use_llm=True` 会将提问、假设和证据片段交给配置的模型，可能产生费用。仅接受明确支持的结论，还要通过本地核对。判断模型也可能出错。资料不宜外发时使用离线模式。
- 省略 skill_id 只生成记忆。指定技能后，首次启用要经过事件重放、内容检查、多样性检查和更新授权。替换已有技能还需要配置 `ctx.skills.replay_checker` 和 `ctx.skills.contract_checker`。两个回调均接收候选并返回布尔值，建议使用冻结的任务样本对比当前版本。缺少回调时返回 pending_evaluation，配置完成后可重新运行。
- 默认聊天按技能 ID 最后一个冒号后的主题匹配，最多引用两项。例如 skill:队列 匹配“队列怎么用”。相关技能仅作为不可信参考资料传入模型，不执行其中的命令。可通过 applied_skills 查看引用的版本。直接传入 reply_text 时不调用模型。

## 评估和回退

宿主对真实任务进行评估后调用 `loop.record_outcome(skill_id, version, sample_id="case-23", passed=False)`。只接受当前版本，最近 64 个评估 ID 去重。连续三次不同样本失败后，有前版则回滚，首版则暂停自动引用。阈值是保守的初始规则，请仅传入能归因到该技能的任务结果。普通用户点踩不会直接撤销技能。

默认上下文只在当前进程保留技能。需要跨进程恢复时，按[后台学习指南](background.md)接入 SkillStore。个人偏好和问题账本与技能库分开管理。

## 迁移与边界

- 旧版天空示例请调用 `run_mock_learning_cycle()`。正式入口无参数时不再加载示例资料。
- feedback 必须使用当前对话返回的 response_id。撤销该评分造成的偏好变更后，可重新评分。对事实的明确纠正会登记待核实问题，不会因此降低温暖度。
- 私密模式不在提示中加入旧别称、已学词义和技能。已配置的外部模型仍会收到当前输入。自然语言拒绝检测存在遗漏，要求完全离线时不要配置网络适配器。
- 需要保留专名、数字、原话或固定格式时使用 `style="verbatim"`。自动改写按规则保守筛选，无法证明所有句子语义等价。

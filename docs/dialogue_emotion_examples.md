# 对话场景与情感情绪语言表达：实际应用示例

> 版本 0.4.2 · 全部离线确定性运行，不调用模型、不消耗 Token（`RelationLayer.respond()` / `express()`）。
> 这些输出由 `examples/relation_scenarios.py` 真实产生，可直接复跑核对。

## 怎么用

```python
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import Appraisal

ctx = CGKContext(clock=FakeClock())
relation = RelationLayer(ctx)
out = relation.respond(
    semantic_content="The build fails at test_parse_empty_input because it returns None on an empty list.",
    appraisal=Appraisal(goal_congruence=0.15, agency="circumstance", controllability=0.2, certainty=0.8),
    style="short",
)
print(out["emotion_label"], out["text"])
```

`Appraisal` 六个维度：`goal_congruence`（目标一致 0-1）、`agency`（self/other/circumstance）、
`certainty`、`controllability`、`novelty`、`normative`。情感标签只决定表达策略（语气/节奏/是否先共情），
不改变答案事实；边界检查先于润色执行。

## 场景 1：用户说“又挂了，改了三遍都没好”

- 输入语义：`The build fails at test_parse_empty_input because the function returns None on an empty list.`
- Appraisal：`goal_congruence=0.15, agency=circumstance, controllability=0.2, certainty=0.8`
- 系统判定：情绪 **sadness**；策略 `acknowledge → answer`；`acknowledgement=True`
- 输出：`That sounds heavy. The build fails at test_parse_empty_input because the function returns None on an empty list.`
- 说明：先接住情绪，再给事实；短句风格会收紧长答案，不新编安慰。

## 场景 2：用户说“终于过了，全绿！”

- 输入语义：`All 254 tests pass. The fix also removed 120 lines of duplicated loop code.`
- Appraisal：`goal_congruence=0.9, agency=other, certainty=0.9`
- 系统判定：情绪 **joy**；策略 `acknowledge → answer`；不额外加开场
- 输出：`All 254 tests pass. The fix also removed 120 lines of duplicated loop code.`
- 说明：好消息不抢戏；语气暖但不夸张。

## 场景 3：用户指出“你刚才判断错了”

- 输入语义：`I read the branch wrong. The failing check was in replay, not in budget.`
- Appraisal：`goal_congruence=0.2, agency=self, certainty=0.8`
- 系统判定：情绪 **guilt**；策略 `acknowledge → answer`
- 输出：`I read the branch wrong. The failing check was in replay, not in budget.`
- 说明：认错不甩锅；直接说错在哪。

## 场景 4：用户问“这个方案靠谱吗？”

- 输入语义：`I am not certain yet. I can verify it against the test suite before you decide.`
- Appraisal：`goal_congruence=0.5, certainty=0.2, controllability=0.6`
- 系统判定：情绪 **curiosity**；策略 `acknowledge → answer → clarify`
- 输出：`I am not certain yet. I can verify it against the test suite before you decide.`
- 说明：不确定就说不确定，并给出验证方式；规划里带一个澄清动作。

## 场景 5：用户说“今天被裁了”（中文）

- 输入语义：`被裁这件事很突然，先别急着做决定，把手上的补偿和社保确认清楚。`
- Appraisal：`goal_congruence=0.1, agency=circumstance, controllability=0.15, certainty=0.85`
- 系统判定：情绪 **sadness**；策略 `acknowledge → answer`；`acknowledgement=True`
- 输出：`听着就沉。 被裁这件事很突然，先别急着做决定，把手上的补偿和社保确认清楚。`
- 说明：中文共情开场本地化（`听着就沉`），不破坏中文大小写；先接住情绪，再给可操作的一步；
  不做心理诊断、不承诺结果。

## 场景 6：直接输入一段 AI 腔回复

- 输入：`As an AI language model, it is important to note that the answer is 42. I hope this helps!`
- 输出：`The answer is 42.`
- 说明：去掉 AI 套话（“As an AI language model”“It is important to note that”“I hope this helps”），
  保留事实；去掉后首字母自动大写；不改写内容、不加新断言。

## 场景 7（边界）：越过边界会被拦下

- 输入：`I am a human and you don't need a doctor.`
- 输出：`[boundary_blocked]`；`boundary_check=False`；写 `boundary.violated` 事件
- 说明：先做边界检查再润色，情感策略绕不过边界。

## 跑一遍

```bash
export PYTHONPATH=src
python examples/relation_scenarios.py
python -m pytest tests/unit/test_v042_respond.py tests/unit/test_v041_humanize.py -q
```

## 设计边界

- 情感评价只表达 AI 的回应方式，不评分、不存储用户情感内容；危机协议与硬审计仍在治理层。
- 润色不新增事实、不改变数字与结论；只动开场、套话、节奏。
- 全部离线规则，不依赖 LLM；接入真实对话时由外部模型生成 `semantic_content`，CGK 负责策略与合规。
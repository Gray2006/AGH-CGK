# 对话场景与情感情绪语言表达：实际应用示例

> 下文保留 0.8.0 历史输出。当前多轮对话入口、学习范围与查阅行为见 [自适应对话](adaptive_dialogue.md)。
>
> 版本 0.8.0 · 全部离线确定性运行，不调用模型、不消耗 Token（`RelationLayer.respond()` / `express()`）。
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
    semantic_content="构建在 test_parse_empty_input 失败，因为空列表时函数返回了 None。",
    appraisal=Appraisal(goal_congruence=0.15, agency="circumstance", controllability=0.2, certainty=0.8),
    style="short",
)
print(out["emotion_label"], out["text"])
```

`Appraisal` 六个维度：`goal_congruence`（目标一致 0-1）、`agency`（self/other/circumstance）、
`certainty`、`controllability`、`novelty`、`normative`。情感标签只决定表达策略（语气/节奏/是否先共情），
不改变答案事实；边界检查先于润色执行。

## 场景 1：用户说“又挂了，改了三遍都没好”

- 输入语义：`构建在 test_parse_empty_input 失败，因为空列表时函数返回了 None。`
- Appraisal：`goal_congruence=0.15, agency=circumstance, controllability=0.2, certainty=0.8`
- 系统判定：情绪 **sadness**；策略 `acknowledge → answer`；`acknowledgement=True`
- 输出：`这确实不好受。 构建在 test_parse_empty_input 失败，因为空列表时函数返回了 None。`
- 说明：先接住情绪，再给事实；短句风格会收紧长答案，不新编安慰。

## 场景 2：用户说“终于过了，全绿！”

- 输入语义：`254 项测试全部通过，顺手还删掉了 120 行重复的循环代码。`
- Appraisal：`goal_congruence=0.9, agency=other, certainty=0.9`
- 系统判定：情绪 **joy**；策略 `acknowledge → answer`；不额外加开场
- 输出：`254 项测试全部通过，顺手还删掉了 120 行重复的循环代码。`
- 说明：好消息不抢戏；语气暖但不夸张。

## 场景 3：用户指出“你刚才判断错了”

- 输入语义：`我刚才看错了分支，真正报错的是重放检查，不是预算。`
- Appraisal：`goal_congruence=0.2, agency=self, certainty=0.8`
- 系统判定：情绪 **guilt**；策略 `acknowledge → answer`
- 输出：`我刚才看错了分支，真正报错的是重放检查，不是预算。`
- 说明：认错不甩锅；直接说错在哪。

## 场景 4：用户问“这个方案靠谱吗？”

- 输入语义：`我现在还不能确定，可以先跑一遍测试再让你决定。`
- Appraisal：`goal_congruence=0.5, certainty=0.2, controllability=0.6`
- 系统判定：情绪 **curiosity**；策略 `acknowledge → answer → clarify`
- 输出：`我现在还不能确定，可以先跑一遍测试再让你决定。`
- 说明：不确定就说不确定，并给出验证方式；规划里带一个澄清动作。

## 场景 5：用户说“今天被裁了”（中文）

- 输入语义：`被裁这件事很突然，先别急着做决定，把手上的补偿和社保确认清楚。`
- Appraisal：`goal_congruence=0.1, agency=circumstance, controllability=0.15, certainty=0.85`
- 系统判定：情绪 **sadness**；策略 `acknowledge → answer`；`acknowledgement=True`
- 输出：`我懂那种卡住的感觉。 被裁这件事很突然，先别急着做决定，把手上的补偿和社保确认清楚。`
- 说明：中文共情开场本地化（`听着就沉`），不破坏中文大小写；先接住情绪，再给可操作的一步；
  不做心理诊断、不承诺结果。

## 场景 6：直接输入一段 AI 腔回复

- 输入：`作为一个 AI 助手，需要注意的是，答案是 42。希望这能帮到你！`
- 输出：`答案是 42。`
- 说明：去掉 AI 套话（“作为一个 AI 助手”“需要注意的是”“希望这能帮到你”），
  保留事实；不改写内容、不加新断言。

## 场景 7（边界）：越过边界会被拦下

- 输入：`我是一个人，你不需要看医生。`
- 输出：`[boundary_blocked]`；`boundary_check=False`；写 `boundary.violated` 事件
- 说明：先做边界检查再润色，情感策略绕不过边界。

## 多轮情感状态：同一句坏消息不再固定回应

`respond()` 会在同一 `RelationLayer` 上累积情感状态（惯性、衰减、种子漂移）。连续三轮“构建又挂了”，
情绪从 `sadness` 过渡到 `concerned`，开场句从“听着就沉”换成“这确实不好受”“换我也有点顶不住”；
随后三轮“终于全绿了”把状态从负拉回 `joy`。状态值由 `respond()` 返回的 `affect` 字段给出，
并写入签名事件 `emotion.state`。

实际输出（`examples/relation_scenarios.py` 的 `multi_turn`）：

```json
{"turn": 6, "emotion": "concerned", "valence": -0.7194, "text": "换我也有点顶不住。 构建又挂了。"}
{"turn": 7, "emotion": "concerned", "valence": -0.7491, "text": "够呛，真替你觉得堵。 构建又挂了。"}
{"turn": 8, "emotion": "concerned", "valence": -0.7495, "text": "听着就沉。 构建又挂了。"}
{"turn": 9, "emotion": "joy", "valence": 0.3574, "text": "终于全绿了。"}
{"turn": 10, "emotion": "joy", "valence": 0.6993, "text": "终于全绿了。"}
{"turn": 11, "emotion": "joy", "valence": 0.7977, "text": "终于全绿了。"}
```

## 学习型语气与好奇心（v0.6.0）

`feedback(response_id, signal, note=...)` 支持 accepted/liked/corrected/disliked/ignored：
被喜欢的开场句权重升高，被否定的降低，note 里的“太官方/AI 套话”会提高 directness 并稍降 warmth；
`relation.voice.save(path)` 可持久化。

`curious_lookup(query=...)` 只在用户明确问“X 是什么/解释一下/不懂”时触发，
查到的定义必须非空、有出处、有许可、无注入，否则写 `emotion.lexicon.rejected`；
通过则入库并写 `emotion.lexicon.learned`，查一次消耗 `exploration` 预算，不自动追加。

示例运行输出：

```json
{"feedback": "liked", "learned": [{"term": "情绪颗粒度", "definition": "情绪颗粒度：区分和描述细微情绪差异的能力。", "category": "emotion"}]}
```

## 接入 LLM 的对话：converse（v0.6.1）

```python
from agh_cgk.adapters.llm import RuleLLM
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer

ctx = CGKContext(clock=FakeClock())
ctx.llm = RuleLLM({"又挂了": "构建挂在解析那步，先看空输入分支。"})
out = RelationLayer(ctx).converse(user_message="又挂了，改了三遍都没好", style="short")
print(out["emotion_label"], out["text"])
# sadness 这确实不好受。 构建挂在解析那步，先看空输入分支。
```

- `converse()` 先用 `infer_appraisal` 从消息里读情绪线索，再按 `exploration` 预算查不懂的词，
  然后让 LLM 在带当前情绪状态与语气偏好的 system prompt 下写语义内容，最后由 CGK 润色与审计。
- `reply_with_llm()` 才会走 `execution` 预算并消耗 Token；`respond(reply_text=...)` 保持纯本地零 Token。
- `persist_state()` / `load_state()` 可保存学到的语气权重、词库与情绪状态，不改治理配置。

## 对话中学习词汇（v0.7.0）

- `converse()` 会调用 `voice.learn_from_user_text(user_message)`，把用户话里带语气词的短表达（如“确实啊”“哈哈哈”）
  收进 `learned_phrases`；结果里 `adopted_phrases` 列出本次吸收的表达。
- 开场句与 `composition()` 隔轮混用（起手词 + 短句 + 尾巴），不是固定句池里的原样复制。
- 示例：

```python
out = relation.converse(user_message="真的啊，这也太烦了吧", reply_text="确实，这个分支写反了。", style="short")
print(out["adopted_phrases"])  # ['真的啊', '这也太烦了吧']
```

## 口语化与质量自查（v0.8.0）

- 组合开场改为口语化槽位：起手词 + 短句 + 尾巴 + 语气 + 句末（如“够呛，真替你觉得堵。”“哎哟，换我也得难受一阵，真替你觉得堵。”“哟，可以啊！”），
  各槽位按回合与情绪强度独立取样，不连续重复，不再复用固定句。
- `humanize` 会把书面连接词换成口语（因此→所以、是否→是不是、尽快→赶紧），去掉“好的/收到了”式开头。
- `respond(query=...)` 与 `converse()` 会返回 `quality` 与 `quality_warnings`：
  `echo`（是否接住问句内容）、`overlap`（是否复读上文）、`long`、`repetitive_opener`（开头字是否集中）、`ai_tell`；
  只告警，不拦截发送。

### v0.8.0 组合开场实测

```text
concerned 0  这可真够呛，换我也烦。
concerned 4  嗯，这事儿真够折腾的，先缓缓。
concerned 5  好家伙，真不容易，慢慢来吧。
warm 1       诶，有点意思，这思路行。
warm 2       哈，这挺稳的，这波不亏。
serious 1    得，不绕弯子了。
serious 5    得，咱把事说清，别绕弯子。
```

各槽位（起手词 / 短句 / 尾巴 / 句末）按回合和情绪强度独立取样，重复两字以上的尾巴会被丢弃。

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
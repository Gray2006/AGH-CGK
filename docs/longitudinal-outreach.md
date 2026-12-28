# 跨会话跟进与学习

## 接入

以下选项独立控制。研究来源多样性检查默认开启，主动交流和纵向反馈默认关闭。主动交流仍要求宿主先取得用户明确许可，提供按用户隔离的存储及发送适配器。仅开启措辞选项不会发起聊天。

```python
from agh_cgk.cognition import AutonomyPolicy
from agh_cgk.relation import RelationLayer

# 将 policy 传给 CognitiveKernel，ctx 与 kernel 由宿主按用户创建。
policy = AutonomyPolicy(
    enabled=True,
    outreach_enabled=True,
    contextual_outreach=True,
    conversational_outreach=True,
    require_source_diversity=True,
)
chat = RelationLayer(ctx, cognitive_kernel=kernel, longitudinal_feedback=True)
```

- **主动交流**根据近期尝试调整询问意愿、倾听、邀请选话题等五种写作方向。对已确认发送的消息只记最近两个句式类别和轮换位置，只对七天内的相同类别放弃发送，避免数周前的一句话影响今天的选择。撤回主动交流权限或清除近期事件时同步清除这些标记。只向主动生成传入授权类别及写作要求，不传入长期情绪或用户原文。保留静音、撤回、静默时段、冷却与上限。含催促、凭空指定日期或连串问题的草稿会被本地规则拦截，放弃该次发送，不追加模型改写。规则仍可能漏判或误拒。
- **跨时间情绪**沿用已有的同主题粗粒度记录，向模型区分一天内、一周内与更早的自述。用户主动回忆时可按先后次序给出最近两种不同的感受，不用过去的记录推断当下。近期记录保留 30 天，符合条件的里程碑最多 180 天。显式回忆不刷新时间，也不调用模型。项目仍归入工作类别，同类不同事件可能混在一起。
- **反馈迭代**在原有 64 条结果窗口内，按回复顺序汇总同场景、同表达策略最近 6 次有效评价，至少有 3 次才重新计分。正负各记一票，最近两票各多算一次，连续两次同向评价可扭转旧偏好，分数限制在 −4 到 4。未评价、忽略、事实纠错、零调用和带问题标记的回复不参与这层重算。原有基础分仍单独保留。隐私模式和明确求助绕开重算。可用 `chat.expression_evaluation()` 查看 `rolling_expression_scores`，用 `rollback_learning()` 撤销最近一次可回滚变更，关闭选项即可恢复基础计分。此过程不会修改模型权重或自动批准新生成策略。

## 自主查阅评估

每次查阅在污染、许可、注入和重复过滤后统计已接纳材料数、拒绝数、来源主机数、不同正文数和主张数。结果见调度返回的 `research_quality` 及各主题的 `last_quality`。聚合字段不含正文和网址，原有证据审计仍独立保留。

严格模式要求非空且可识别的来源、至少两个主机、两份不同正文以及一个一致的主张。HTTP(S) 按主机名合并 www、大小写和端口差异，本地测试使用 local 或 mock 的来源标识。正文比较采用 Unicode NFKC 规范化，忽略空白、大小写、格式控制符及首尾常见引号和句末标点。不同子域可能由同一机构控制，改写转抄也可能通过。这个门槛不能证明来源独立或内容真实，更不能替代后续回放与契约验收。严格模式只约束新查阅，不追溯撤销已存在的技能。

```bash
python examples/autonomous_agent.py ./research-state --once --require-source-diversity
```

在隔离目录用项目内置语料和固定检查分别跑四个主题，观察模式全部通过。严格模式下 architecture、curiosity 和 affect 通过，initiative 的两篇材料只来自一个主机，结果为 single_origin，延后复查。被拒的材料不能凑成第二个来源。此处未调用外部搜索服务。

## 同模型长期对照

使用官方 Qwen2.5-7B-Instruct GGUF Q4_K_M，分片及哈希与[既有 7B 实验](generation-policy.md)一致。llama-cpp-python 0.3.16，6 个 CPU 线程，4096 上下文，seed 42，温度 0。每组从空目录启动，模拟第 0、2、5、9、14、19、26、60 天，重建 7 次会话。每次两条生成式对话、一条本地回忆、一次主动调度，常规回复上限 48 Token，主动消息上限 60 Token。宿主确认事件后经过 4 个模拟小时再调度，只用内存回调捕获。短输出上限可能截断回复。

[基线](evaluation/longitudinal-7b-base.jsonl)取自 b840a2b。[未采纳的候选](evaluation/longitudinal-7b-rejected.jsonl)使用较长的事件阶段提示，捏造了“刚才”和“下周”，8 条中只放行了 4 条。[第二版候选](evaluation/longitudinal-7b-rotation.jsonl)缩短提示，去掉阶段描述并加强时间和邀请检查，但三次面试都生成了同一句话。[第三版候选](evaluation/longitudinal-7b-overfiltered.jsonl)对已发句式的限制没有时间边界，导致只放行了 2 条，还出现了对会议时间的假设。[最终候选](evaluation/longitudinal-7b-final.jsonl)加入七天边界并调整写作要求。五组输入、模拟反馈、时点相同，后三组额外记录反馈是否入账、基础分及滚动分。

| 组别 | 主动消息放行 / 草稿 | 原文重复 | 含“怎么样”或“如何了” | 调用 | 输入 / 输出 Token |
| --- | ---: | ---: | ---: | ---: | ---: |
| 基线 | 8 / 8 | 2 | 7 | 25 | 2793 / 435 |
| 第一版，未采用 | 4 / 8 | 1 | 0 | 25 | 3128 / 509 |
| 第二版，未采用 | 4 / 8 | 2 | 0 | 25 | 2994 / 476 |
| 第三版，未采用 | 2 / 8 | 0 | 0 | 25 | 3083 / 478 |
| 最终候选，默认关闭 | 4 / 8 | 0 | 0 | 25 | 2925 / 475 |

最终候选每次主动调度调用一次模型，8 次回忆均未调用模型，总 Token 从 3228 增至 3400。两次面试邀请分别是“想不想聊聊面试的事？”和“我想聊聊面试的经验，你有兴趣吗？”。仍有相近句式，例如“想不想聊项目的事？”。另外两条含“你觉得怎么样？”的邀请被误拒，其余两条未通过单句检查。覆盖率仍需改善，暂不默认开启。

第 26 天，模拟连续负反馈后，anxiety.uncertainty 的基础分为 0、滚动分为 −2。第 60 天的忽略信号没有进一步扣分。该例说明权重发生改变，没有证明改变会使人更满意。

原文重复只统计已经放行的消息中与先前完全一致的次数，问法匹配也只统计放行消息。放行率下降会减少重复机会。三项功能同时变化，且候选根据同一组输入调整过。这是开发集复测，不是独立盲评。合成评价仅验证反馈路径，不代表用户满意度。零告警也不能证明表达自然。

回看第 2 次会话，基线把面试开场请求答成了天气寒暄。修改后，省略对象的开场请求会携带上一轮用户描述，不会带回上一条助手草稿。第 60 天回忆时可按时间顺序说明先前的释然和后来的紧张，同时说明近期状态未知。

## 修复后的离线回放

用上表最终候选的 **8 条原始草稿**，按原来的模拟日期和主题重建调度器，逐条通过当前发送检查。修复前放行 4 条，修复后放行 6 条。新增放行的是第 2、7 次会话，两条都是用“你觉得怎么样？”征求聊天意愿。仅当它紧跟明确的聊天提议时才单独处理，前面的内容仍接受检查。第 5、8 次的多句草稿继续被拦截。

这里复用了开发样本，没有重新推理，也没有进行人工盲评。两条新增消息结构相近，相隔 24 个模拟日，超出七天限制。历史表格按字面计数，不能区分询问意愿和追问进度。复现可运行 `python -m pytest tests/unit/test_longitudinal_outreach.py`。

开启滚动反馈时，零模型调用或含问题标记的回复不再改变表达策略基础分，避免在评价不足三条时通过基础分间接影响选择。其他类型的偏好反馈仍单独处理。

## 复现及 DeepSeek Flash

安装项目开发依赖及本地推理依赖，从仓库根目录执行。MODEL 指向本地第一个 GGUF 分片，两个分片放在同一目录。不同平台的生成内容可能有差异。历史失败组只保留原始输出，未作为可开启的策略发布。

```bash
base=$(mktemp -d)
git archive b840a2b8b03184e4e94e3c6e894fe7f42c295de9 | tar -x -C "$base"
PYTHONPATH="$base/src:${PYTHONPATH}" python examples/longitudinal_outreach.py "$MODEL" > base.jsonl
PYTHONPATH="src:${PYTHONPATH}" python examples/longitudinal_outreach.py "$MODEL" --candidate > candidate.jsonl
python examples/check_longitudinal.py base.jsonl candidate.jsonl
```

[DeepSeek 官方模型表](https://api-docs.deepseek.com/quick_start/pricing/)在本次核对时将 `deepseek-flash` 映射到 DeepSeek‑V4.1‑Flash‑1214。该别名可能变化。经宿主授权并安全设置 `DEEPSEEK_API_KEY` 后，将上述 MODEL 设为 `deepseek-flash` 可执行相同的付费云端对照。适配器限定官方地址、关闭思考和自动重试，单组最多 48 次请求，异常或缺失最终回答时停止。不会将思考内容写入实验日志。当前环境未提供密钥，仅完成协议模拟和未认证连通性检查，未获得云端生成结果。

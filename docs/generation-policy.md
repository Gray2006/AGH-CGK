# 任务级采样与低负担生成（开发中，未发布）

本批次在动态表达草稿上增加**明确 opt-in** 的生成策略，不修改正式版本号或已有默认行为。目标是通过一次任务级解码选择、固定指导去重、较严格的可选修订次数和实际 Token 记录，探索自然度与成本之间的权衡。不增加模型分类器、额外评分模型或常驻依赖。

## 接入

```python
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.generation import DialogueGenerationPolicy

chat = RelationLayer(ctx, focused_context=True, generation_policy=DialogueGenerationPolicy())
out = chat.converse(user_message="我终于完成了这个作品，可心里有点空落落。")
print(out.get("generation_control"))  # 温度请求与转发状态、成本门槛及实际修订Token
```

如需仅使用低负担路径、保留底层提供商默认采样，设置 `DialogueGenerationPolicy(sampling_enabled=False)`。没有传入 policy 时行为保持原样。交互示例可用 `python examples/adaptive_chat.py --chat --focused-context --generation-policy economy`（采样模式将 economy 换成 adaptive；先按原说明配置模型）。

- 本地按显式情绪、倾听或实际求助、细粒度强度和事实风险选择固定温度：普通表达0.55、温和/强烈负向0.35、明确适合轻松回应0.65、实际帮助及风险/事实相关0.1、可选修订0.2。未识别为情绪且无事实风险的普通任务仍使用提供商默认设置。原样复述、已知个人词义等本地路径不消耗模型调用。
- 仅向签名明确接受 `temperature` 或显示声明支持该参数的适配器转发。旧适配器忽略它而不是重试另一个签名。温度限定有限实数 0..1，拒绝无穷、NaN、布尔值或越界值；低温也不保证真实、可靠、确定性或相同风格。
- RealLLM 对已知兼容的 Ollama 和明确关闭思考的官方 DeepSeek chat-completions 可自动识别；自定义端点须在确定接口支持后设置 `CGK_LLM_TEMPERATURE_SUPPORT=enabled`，`disabled` 可显式禁止。DeepSeek 官方思考开启或未明确关闭时不转发温度，也不会擅自切换思考模式。适配器的“forwarded”或“sent”表示参数已送出，不保证提供商实际采用；不支持的适配器返回空转发值。
- 固定指导去重只涉及包内控制文本，不截断用户问题、事实引用或技能材料。情绪细节、前后转折、否定、显式意图和实际求助的保护保留。
- 可选修订仍基于旧的滚动额度，额外限制最近16条生成至多1次，并检查已记录的可选修订实际输入输出 Token 占比（默认12%）。旧状态分项缺失时用明确的近似估计；这是历史门槛而非严格预估的货币上限。关键角色错误、无效复述等修订仍遵循原有保护和账本预算；不因经济策略强行跳过关键修复。
- 私密模式不记录滚动个人生成窗口；启用低负担策略时不增加可选修订，关键修复仍可在原预算中尝试。新增数字字段可从旧 profile 兼容恢复，无原始对话或额外敏感记录。

## 参考依据

[DeepSeek Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/) 与 [Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/) 说明非思考温度与思考模式的区别；[Ollama Chat Completions](https://docs.ollama.com/api/openai-chat-completions) 支持温度；[llama-cpp-python API](https://llama-cpp-python.readthedocs.io/en/latest/api-reference/) 支持本地温度及 seed 参数。本批只做协议模拟和真实本地 Qwen 对照，未取得官方云模型调用授权，不能宣称官方 API 表达实测。

## 真实本地对照：Qwen2.5 3B（40轮）

同一源码、Qwen2.5-3B-Instruct、40 个合成输入与5次会话重启，比较控制组、仅低负担和低负担加任务级采样。三组均采用相同种子和每段相同输出限制；记录实际调用与 Token、修订、保守表达警告、开头类别与跟进例子。人工质量盲评尚未开展，不以启发式规则或采样温度代替真人自然度。另用官方 Qwen2.5-7B-Instruct GGUF Q4_K_M 的前两个合成会话做独立模型规模对照（每组16轮），不把跨模型差异归因于框架。模型权重只放本地测试缓存，不打包进项目。


| 同模型策略 | 调用 | 输入 Token | 输出 Token | 合计 | 相对控制组 | 警告轮次 | 文字约束 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 控制组 | 42 | 4238 | 806 | 5044 | — | 2 | 13/15 |
| 仅经济 | 40 | 3781 | 857 | 4638 | -8.05% | 0 | 14/15 |
| 经济+采样 | 40 | 3726 | 903 | 4629 | -8.23% | 1 | 12/15 |

三组原样复述均正确（无模型调用），语义剩余重复均为0；控制组固定开头连续重复1轮，其余0轮。默认成本、原样复述门槛均通过。但采样组文字约束明显退步，绝不因节约 Token 自动晋升。真实模型回复例：用户“我终于考过了，可突然觉得有点空落落的。”，控制“恭喜你，有什么想分享的吗？”，仅经济“是考试后的失落感吗？有时候成功后会有些空虚，但慢慢就会好起来的。”；虽然更注意落差，仍有泛泛安慰。用户明确“但现在给我一个具体的道歉方法。”时两个候选都错误地延续前一轮拒绝建议的立场：“我已经说过，你先说你想表达的内容，不要给我建议。”，控制也不够实用。该例表明低成本和自然表达指标不会捕获所有角色或意图错误，后续优先处理请求切换，而非继续无条件提高随机性。

日志：[控制](evaluation/generation-policy-control-40.jsonl)、[经济](evaluation/generation-policy-economy-40.jsonl)、[采样](evaluation/generation-policy-adaptive-40.jsonl)。运行源码树 `7123c6dba65099e5b66b27cc4358e6e0d0d0b9f2`；后续只为评估工具添加可选会话数量、比较器和文字约束，核心生成代码未改。模型调用为本地真实推理，非 DeepSeek 云端；输出上限64，seed=42，控制和经济温度0，采样依据策略；3B Q4_K_M 文件 SHA-256 `626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d`。结果非人工自然度评分。7B 探针结果见下。


## 官方 Qwen2.5 7B 权重：同模型16轮复测

使用 [Qwen 官方 Qwen2.5-7B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/tree/bb5d59e06d9551d752d08b292a50eb208b07ab1f) Q4_K_M 两个分片，SHA-256 为 `dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db` 与 `539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a`。同一核心源码、前2个会话16轮、相同 seed 与输出上限、6 CPU 线程。不是 DeepSeek，不是云 API，也不是人工盲评。

| 同7B模型策略 | 调用 | 输入 Token | 输出 Token | 合计 | 相对控制组 | 文字约束（8条覆盖） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 控制 | 15 | 1449 | 339 | 1788 | — | 7/8 |
| 经济+采样 | 15 | 1416 | 378 | 1794 | +0.34% | 6/8 |

两组警告轮次、重复开头和剩余语义重复均0，原样复述正确且零调用；成本门槛通过。但控制未满足空落表达的第二组规定，自适应未满足完成事实规定及平静语境规定。用户“我其实很平静，不是焦虑。”时，控制“那很好，保持平静是一种很好的状态。如果你需要分享或讨论什么，随时告诉我。”，采样“那你能告诉我你想要讨论什么吗？”；采样并未改进该场景。道歉问题7B两组都给出具体步骤，但在64 Token输出上限处截断，不能当作完成答案。7B比3B更不容易出现该道歉角色反转，却仍出现套话与未经请求的建议，不能从不同模型/量化的少量样本推断普遍提升。当前推荐经济模式作为低成本候选继续评估，不默认启用动态温度，不自动晋升。

日志：[7B 控制](evaluation/generation-policy-qwen7b-control-16.jsonl)、[7B 采样](evaluation/generation-policy-qwen7b-adaptive-16.jsonl)。

## 可复用成本与字面控制门槛

```bash
python examples/compare_dialogue_runs.py BASELINE.jsonl CANDIDATE.jsonl --scope same-model --require-cost
```

比较器在本地校验日志必须完整、逐轮输入与会话完全对齐、逐轮调用与 Token 和最终汇总一致；拒绝截断、错序、错题、零调用却有 Token 或不一致汇总。默认成本门槛候选不高于基线105%、不增加模型调用；原样复述对照另行核验。固定开头类别在所有候选上统一复算。输出只包含统计与变差的轮号，不包含聊天原文，不增加模型调用。scope 表示实验者已核对的设置而非工具自行证明模型一致；自动成本通过不等于人性化表达通过。保留草稿不发版。

### 合成场景约束

```bash
python examples/score_expression_acceptance.py RUN.jsonl
# 前两个会话的16轮探针，显式标出缺失场景
python examples/score_expression_acceptance.py SHORT_RUN.jsonl --allow-subset
```

附有15条已知合成输入的文字约束，例如完成后空落需要同时涉及完成事实与落差、明确倾听不催行动、短跟进不得假设网站、明确实用求助提供实际方法、以及时间原样复述。规则只检查有限字面组、禁止的表达和零调用控制，不运行任意外部规则代码，也不把通过率当作真人自然度。缺失或不同输入拒绝评分，短探针显式报告覆盖范围；同义词漏检和假阳性需要独立审查。它提供自我迭代可重跑的独立验收信号，而非自动批准模型自评。

后续具体求助切换的单独修复及16轮复测见 [明确求助切换](practical-intent.md)。

策略候选的独立验收、宿主批准与回退流程见 [生成策略试验](policy-trial.md)。

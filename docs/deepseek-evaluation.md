# DeepSeek 真实模型补充试验及官方 API 兼容

## 模型与条件

本地真实模型为 [DeepSeek-R1-Distill-Qwen-1.5B](https://huggingface.co/deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B)，使用 [bartowski 发布的 Q4_K_M GGUF 量化](https://huggingface.co/bartowski/DeepSeek-R1-Distill-Qwen-1.5B-GGUF)，SHA256 `1741e5b2d062b07acf048bf0d2c514dadf2a48f94e2b4aa0cfe069af3838ee2f`。本地 llama-cpp-python 0.3.16，CPU，4 线程，4096 context，seed 42，temperature 0.6、top_p 0.95。输入为原 v0.12.0 长对话实验的合成中文对话；复用本地 BGE 语义编码器。未取得官方 API 密钥，无云端付费请求，不能把小型蒸馏版结果外推到官方 DeepSeek Flash、V4-Pro 或完整 R1。

遵循模型卡建议，正常推理模式把指导和当前消息合为 user message，使用 DeepSeek 的实际对话 token 模板并显式开始思考；只将明确闭合思考区块后的最终回答传入 CGK，其余不保存。额度耗尽且未出现完整最终回答时明确失败，实际生成 Token 全部计入。直接短答模式是在输出前缀显式闭合思考区块的诊断性消融，**不是**官方 R1 推荐的推理设置，也不等同于官方 Flash 的原生非思考模式。

## 低 Token 模式与扩大预算试验

- 192 Token 上限的正常推理：连续前 8 轮没有完整最终回复，各用尽 192 输出 Token，合计 1536。基于这个重复失败信号提前结束该设置，不把其余 28 轮写成已运行。
- 768 Token 上限的扩大预算单轮：第一个情感倾听问题得到了最终回答，实际输入 135 Token、输出 290 Token，其中以模型 tokenizer 估计约 269 Token 属于思考。最终回复：“没有通过，很遗憾。希望你继续努力，找到自己的优势，争取下次机会。”仍偏通用建议，不完全满足先倾听的明确要求。可见额外推理成本不保证更自然的陪聊体验。
- 96 Token 上限的直接短答诊断（初始 v0.12.0 前 12 轮）：13 次模型调用，输入 2423、输出 840，5 轮无最终回复；出现误把用户的面试写成自己的经历、机械客套和偏题。下一节记录针对角色错误修补后的长对话。

## 官方 API 兼容调整（仅协议测试）

依据 [DeepSeek 官方首次 API 调用](https://api-docs.deepseek.com/) 与 [Chat Completions 接口](https://api-docs.deepseek.com/api/create-chat-completion/)，当前推荐 `deepseek-flash` 和 `deepseek-v4-pro`，旧 `deepseek-chat`、`deepseek-reasoner` 已退役（[官方更新说明](https://api-docs.deepseek.com/updates/)）。保留 DeepSeek 后端公开入口，官方默认模型改为 `deepseek-flash`、正常对话默认传 `thinking.type=disabled`，用户明确要复杂推理时为专用研究上下文配置 `CGK_DEEPSEEK_THINKING=enabled`；`auto` 省略此参数使用提供商策略。旧官方别名映射到现代 Flash 对应模式，第三方自定义兼容端点的旧模型名称不擅自替换。

```bash
# 在宿主环境中安全设置 DEEPSEEK_API_KEY 后运行，不要把密钥写入仓库。
export CGK_REAL_LLM=1
export CGK_LLM_BACKEND=deepseek
export CGK_LLM_MODEL=deepseek-flash
export CGK_DEEPSEEK_THINKING=disabled
python examples/adaptive_chat.py --chat --focused-context
```

真实 API 协议回归使用模拟 transport，不读取或暴露 `reasoning_content`，仅提取最终回复，使用 API 的总 completion_tokens 计费记录。后续有宿主授权的 API 密钥时再进行同样的 36 轮官方在线 Flash/V4-Pro 对照；当前没有做该项实测。

## 复现

```bash
python examples/deepseek_eval.py MODEL --threads 4 --max-tokens 192 --limit 8 --embedding-cache DIRECTORY
python examples/deepseek_eval.py MODEL --threads 4 --max-tokens 768 --limit 1 --embedding-cache DIRECTORY
python examples/deepseek_eval.py MODEL --threads 4 --max-tokens 96 --direct-answer --embedding-cache DIRECTORY
```

此脚本只记录最终回答、实际调用与 Token 计数；不会记录模型内部推理文字。生成模型文件不打包、不推送。真实人性化表达仍需盲评，推荐普通陪聊使用指令／非思考型模型，复杂推理作为独立慢路径而非每句话都引入高额思考费。

## 最终 36 轮直接短答诊断与自主认知控制

在修补已观察到的“我昨天面试也未能通过”角色混淆后，以同一小型蒸馏模型、96 Token 上限、非官方直接短答设置完整执行全部 36 轮；第 18 与 30 轮后恢复个人状态。

| 指标 | 本地 DeepSeek R1 蒸馏版直接短答 |
| --- | ---: |
| 对话轮数 | 36 |
| 需要模型生成／本地直接执行 | 27 / 9 |
| 实际模型调用（含额外修订） | 30（额外 3 次） |
| 输入／输出 Token | 4984 / 2319 |
| 总 Token | 7303 |
| 被截断或不能取得最终回复的生成 | 19 次 |
| 最终空回复降级 | 17 轮 |
| 最终启发式问题轮数／语义重复轮数 | 19 / 8 |
| 三次主题历史回忆 | 3/3 |
| 两次词义回忆（含更新） | 2/2 |
| 原样复述／未知编号控制 | 1/1、1/1 |

第一次把用户的面试失利写成自己经历的问题已新增检测，最终实测首轮重试仍不可靠时明确返回“这次没能生成可靠的回应。”，没有放出该条错误亲历声明。不过第 13 轮仍把画画说成自己的兴趣、第 3 轮仍是通用客服问候，且大批生成达到额度上限。普通短答模式对这个 R1 小蒸馏模型的表达质量并不理想。记忆回忆和原样复述等由框架确定性完成，不是模型本身已经学会长期情感记忆。

另用同一模型执行 `examples/cognitive_eval.py MODEL --deepseek-direct`：四个公开研究摘要主题成功核验和发布，研究模型调用为零。真实小模型的主动消息草稿消耗 103 个输入和 60 个输出 Token，因未生成合格的最终邀请被拒绝，模拟 transport 发送 0 次；重新打开状态后无重复联系。相比 Qwen 3B 的一次实际成功捕获，这显示模型选择对主动对话效果有直接影响；治理边界在失败时仍生效。

**结论**：现有实测支持 CGK 能与真实 DeepSeek 小蒸馏模型连接、持久记忆和学习机制不依赖模型思考，但不能证明该模型适合低成本陪聊。复杂学习、核验和迭代需要时才使用思考模式；真正部署建议验证官方 `deepseek-flash` 原生非思考模式，并与更强模型进行独立质量和 Token 比较。未取得官方 API 密钥，未声称测试过官方 Flash/V4-Pro 的语言效果或实际云端成本。官方协议兼容修复与角色回归的最终离线测试数为 541 项（Python 3.11/3.12 各通过）。

原始可审查记录：

- [正常推理 192 上限，提前结束](evaluation/deepseek-r1-192-thinking-early-stop.jsonl)
- [正常推理 768 上限，单轮](evaluation/deepseek-r1-768-single.jsonl)
- [初始直接短答 12 轮](evaluation/deepseek-direct-v0120-12.jsonl)
- [修复后直接短答 36 轮](evaluation/deepseek-direct-final-36.jsonl)
- [自主认知和主动消息控制](evaluation/deepseek-autonomy.jsonl)

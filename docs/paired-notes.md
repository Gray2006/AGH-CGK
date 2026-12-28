# 开放笔记和独立风格复核

## 用户控制的本地笔记

为每个用户单独配置一个受保护的 SQLite 路径。默认不创建。接入可离线工作的中文编码器后，可以用不同说法查询同一件事。

```python
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.notebook import LocalNotebook

notes = LocalNotebook(path, local_encoder=embed)
chat = RelationLayer(ctx, notebook=notes)
for message in (
    "记住：我用蓝晒工艺印出植物标本的轮廓",
    "回忆：我学的植物印染方法",
    "更正：蓝晒→我改用拓印记录叶脉",
    "忘掉：拓印",
):
    print(chat.converse(user_message=message)["text"])
```

宿主应先获得用户同意。仅处理带逗号或冒号的显式命令，允许任意主题的短文本。查询按原文匹配、相邻字对和可选的向量相似度排序。分数低于 0.63 或前两条相差不足 0.12 时不返回内容。更正和删除必须由原文片段唯一定位。读取直接引用原文，不通过生成模型改写。不能据此推断系统可以自动理解任意日常叙事。

每库最多 64 条，每条最多 200 字符，超过 90 天的记录在下次有效操作时清理。**数据库是明文**，敏感词过滤覆盖有限。宿主负责隔离、加密存储与备份清理。笔记不随普通状态快照复制，命令及返回原文不进入后续模型对话历史。隐私模式不访问数据库。编码器必须在本地运行。

### 跨会话检索实测

使用 Xenova/bge-small-zh-v1.5 的 model_quantized.onnx 与 tokenizer.json。安装 onnxruntime 和 tokenizers==0.21.4 后运行 `python examples/local_notes.py 模型目录`。四条记录分四天写入，第 54 至 59 天逐次重建对象查询。校准题外的早期四题仅召回一条，工作区清理前未归档明细。

[新题首测](evaluation/local-notes.jsonl)中，设备名“手机”导致一条写入被拒。[调整后复测](evaluation/local-notes-retry.jsonl)四条均可写入，字面匹配命中 0/4，加入向量后 3/4，两道无关题都未返回笔记。“教长辈预约看病”仍未匹配“教老人用智能手机挂号”。原题复测不计为新的独立验证。

## 从反馈提出候选

`PairedTrial(examples)` 接受同一用户同一场景的（提问、实际回复、是否喜欢）三元组。正负例各至少四条，负例长度中位数达到正例的 1.5 倍时，按正例长度提出简短且紧扣细节的生成约束。这次对照只测试长度。结合日常对话检查还可以[从多维反馈生成改进方向](grounded-dialogue.md)。

宿主通过两次 `trial.review(batch)` 提交独立比较。每批四个（提问、基线输出、候选输出、胜者）四元组，胜者为 baseline、candidate 或 tie。两批各至少三胜且各项保护条件通过，才允许 `RelationLayer(ctx, paired_trial=trial)` 在匹配的场景中应用。手工创建试验时默认场景是焦虑。重复问题按去标点摘要拦截，无法识别所有改写。宿主负责核实评分来源、盲评和样本独立性。通过后可由宿主通过 `chat.feedback` 按回复标识提交反馈，连续两次负评暂停。试验对象仅在内存中，重启默认不采用。

## 大模型对照

运行 `python examples/paired_long.py 模型文件`。使用 Qwen3-30B-A3B-Instruct-2507 UD-IQ1_S，llama-cpp-python 0.3.38，ChatML，温度 0，每次最多 64 token。用此前 16B 的长度指标和一条合成校准样本提出 37 字目标。离线适配器追加候选约束，不给线上策略投票。八组新问题每隔模拟十天恢复一次各组快照。没有真人评分，关键词与短句完成率只用于故障定位。

[完整 16 条记录](evaluation/paired-30b.jsonl)。两组分别调用 8 次。以不超过 45 字符且以中文句末标点结束为准，基线 3/8，候选 8/8。按预先选定的场景关键词检查，基线 6/8，候选 7/8。第 10 天候选擅自添加画展时间“今晚”，第 60 天声称对方提到过某片水域，第 30 和 40 天连续使用“慢慢来”。这组结果不足以通过自然表达验收，未提交采纳票。模拟时间覆盖 70 天，只有八轮每组，不能代表长期真实用户使用。

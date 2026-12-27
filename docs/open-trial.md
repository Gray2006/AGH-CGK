# 给经历起名，减少重复表达

## 接入

```python
from agh_cgk.relation import RelationLayer

chat = RelationLayer(ctx, open_memory=True, longitudinal_feedback=True)
chat.converse(user_message="请记住，修复老收音机又叫旧物修复，让我很开心。")
chat.converse(user_message="还记得我做旧物修复时的心情吗？")
chat.forget_named_event("旧物修复")
```

开放的是事件名称，支持用户给出的别名和少量句式变化。系统不靠模型猜测同义关系。名称限 2 至 24 个汉字或英文字母，可不指定别名。也支持“请记住，我终于学会拉花了，我很自豪。”感受限于代码中的 13 类。默认关闭，需要宿主启用且用户明确请求保存。纯查询命中不调用模型。普通对话、未命中查询及包含其他任务的请求仍可能发给宿主配置的模型。

- 每份资料最多保留 16 条，90 天过期，回忆不续期。记录包含名字和别名的 SHA-256 摘要、最新及上一种不同感受与时间。低熵名称可以猜测，摘要不能当作加密。请勿用来存敏感信息。
- 用任一名称调用 forget_named_event 可清除当前记录及回滚快照，省略参数清除全部命名事件。forget_emotions() 同样清除全部。删除后要重新保存宿主管理的资料，先前导出的副本不会自动更新。隐私模式不读取或新增这些记忆。旧版程序可能无法载入新字段。
- 开启纵向反馈后，按去标点后的回答摘要检查最近 12 个回忆表述，优先用没说过的版本，再考虑最久未用的版本。可选表述有限，不能保证永不重复。近两条回复的开头或结尾相同时，生成提示会指出需要调整的位置，不把历史原句写进系统提示。
- 用户选择减少夸奖时，移除部分可独立删除的感叹词。普通生成在有正文时清理常见 AI 自我介绍和例行免责声明。明确引用、翻译和逐字任务保留原意。不为这些处理增加生成调用，也不删除必要的事实澄清。

## 45 天模拟会话对照

基线 d9449f2。两组在第 0、4、12、45 天各重建一次会话。使用与[前次实验](continuity-trial.md)相同的 Q2_K 权重、CPU 6 线程、温度 0、种子 42，普通回复上限 64 token。两种模型分别使用不同脚本，不作横向排名。

| 指标 | 基线 | 候选 |
| --- | ---: | ---: |
| Qwen 14B 后三次朋友回忆的不同表述 | 1/3 | 3/3 |
| Qwen 14B 普通回复中以“太好了”或“那真是太好了”开头 | 3/8 | 0/8 |
| DeepSeek 16B 后三次朋友回忆的不同表述 | 1/3 | 3/3 |
| DeepSeek 16B 收音机及其别名查询本地命中 | 0/2 | 2/2 |
| DeepSeek 16B 模型调用 | 12 | 9 |

14B 两组各调用 8 次。复用[前次候选](evaluation/episode-candidate.jsonl)作为基线。[首轮](evaluation/open-14b-first.jsonl)仍有短句夸奖，修正后用[原脚本](../examples/episode_trial.py)重跑得到[最终记录](evaluation/open-14b-final.jsonl)。仍出现“恭喜你！”和用户没有明确说过的“辛苦的复习”。表中只计算指定开场，不能据此宣称消除夸奖或提高真人满意度。

[16B 基线](evaluation/open-16b-base.jsonl)把旧物修复误答成朋友吵架。[16B 候选](evaluation/open-16b-candidate.jsonl)两次均取回开心。基线两次查询共调用三次模型。其余普通生成未见改善，仍有中英文混杂、重复和截断。16B 运行于短句调整前的 ac7027d，记忆改善来自本地检索和表达选择。实验使用固定样本，没有真人打分。

用当前目录的[同一脚本](../examples/open_trial.py)分别引入两个版本的源码。D16 指向 DeepSeek-V2-Lite-Chat Q2_K 文件，Q14 指向 Qwen2.5-14B-Instruct Q2_K 第一片。

```bash
git worktree add --detach ../open-base d9449f2
git worktree add --detach ../open-first ac7027d
PYTHONPATH=../open-base/src python examples/open_trial.py "$D16"
PYTHONPATH=../open-first/src python examples/open_trial.py "$D16"
PYTHONPATH=src python examples/episode_trial.py "$Q14"
python -m pytest tests/unit/test_open_trial.py
```

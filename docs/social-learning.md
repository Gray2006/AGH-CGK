# 跨会话情感记忆与反馈验证

本轮在 [PR #11](https://github.com/Gray2006/AGH-CGK/pull/11) 的候选分支上继续开发。保留原有授权、预算、隐私和撤回入口，没有新增默认模型调用。

## 七个可复现的问题

同一份 [七项独立测试](../tests/unit/test_seven_regressions.py) 在主线 `17c39f1` 和上游草稿 `656a35a` 上各失败 7 项，本分支通过 7 项。它们只检查行为，不依赖新接口。

| 输入 | 预期 |
| --- | --- |
| 我希望以后别再主动联系我 | 全局停止主动联系 |
| 我希望以后别再问面试 | 仅静音面试 |
| 我明天要面试，但也可能取消 | 不登记确定行程 |
| 我明天要面试，不过还没最终确定 | 不登记确定行程 |
| 我和朋友吵架了，我很难过 | 朋友 · 失落或委屈 |
| 我和家人团聚了，我很开心 | 家人 · 开心或期待 |
| 同事抢了我的功劳，我很生气 | 工作 · 生气 |

语义规则只覆盖有限句型。跨分句的保留意见约束前一件事，单独说明的其他安排仍可识别。涉及他人时，只为限定的共同经历和紧随其后的第一人称感受放行。转述、假设和拒绝保存仍受过滤。不会按姓名区分不同朋友。

情绪摘要只含固定类别、当前和先前的感受类别、计数与时间。旧的 relationship 记录不会被猜测为某个具体关系。调用 `chat.forget_emotions("relationship")` 同时清理旧类、朋友、家人和伴侣，包括里程碑及回滚快照。单类可用 friendship、family、partner。显式询问过往感受不会刷新有效期。

## 如何控制学习

- “这次说得详细一点”“这次别开玩笑”临时覆盖简短或幽默偏好。识别“我想要一句不伤和气的开场白”等具体求助。倾听时允许“你可以继续说”，仍检查建议。主动草稿若声称自己正在准备考试或研究项目等无依据活动，可被拒绝，不重试。
- 替换策略按方向分别累计。最近四次替换出现质量告警，或最近两次替换连续收到负面反馈，就排除这条自动替换路径。未评分的告警也计入。显式启用 `longitudinal_feedback=True` 后可在表达评估中查看 `substitution_vetoes` 和 `replacement_review`。旧告警随有限窗口退出，机制不修改模型权重。
- 自主研究仍需宿主显式开启。可为公开主题预先批准两条不同的检索词。没有备用词时继续主查询。每轮只用一个查询，不从用户谈话拼接搜索词。

```python
from agh_cgk.cognition import ResearchTopic

topic = ResearchTopic(
    "queue",
    "queue",
    corroboration_query="queue independent replication",
    counterexample_query="queue ordering counterexamples",
)
```

来源不足、内容重复或证据缺失时尝试补证，结论冲突或验证失败时尝试反例。相同备用模式不会连续使用。备用检索强制检查原主题词、不同来源、不同正文和一致主张，再经现有回放、契约和提交许可检查。主题词匹配可能漏掉同义改写，多个域名也可能转载同一错误。本轮用本地可控检索器验证分支和拒绝路径，没有评估开放网络的事实准确率。[专项测试](../tests/unit/test_semantic_learning.py)

## 真实模型开发对照

[基线逐轮记录](evaluation/social-14b-base.jsonl) · [候选逐轮记录](evaluation/social-14b-candidate.jsonl) · [固定时间线](../examples/social_timeline.py) · [离线核验](../examples/check_social.py)

比较主线 `17c39f1` 与含 #11 的本分支，无法将生成差异全部归因于本次改动。两边都显式开启聚焦上下文、纵向反馈与对话式主动邀请，关闭自主研究。10 次会话从模拟第 0 天跨至第 92 天，每次恢复资料，完成两轮生成、一次本地回忆，再模拟经过 4 小时生成一次邀请。反馈为脚本指定，消息仅在内存捕获。没有真人参与，也没有对外发送。

| 指标 | 主线 | 候选 |
| --- | ---: | ---: |
| 普通对话调用 / 主动草稿调用 | 20 / 10 | 20 / 10 |
| 本地回忆命中 / 查询 | 3 / 10 | 10 / 10 |
| 回忆调用模型次数 | 0 | 0 |
| 主动邀请放行 / 拒绝 | 6 / 4 | 3 / 7 |
| 普通回复以“太好了”开头 | 5 / 20 | 5 / 20 |
| 普通回复逐字重复 | 0 | 0 |
| 输入 / 生成 token | 3202 / 452 | 3403 / 486 |

回忆按主题标签和“后来”之后的最新感受关键词核验。第 36 天转述朋友难过，没有覆盖用户自己的和好经历。第 92 天从较早的摘要取回先失落后开心的变化，并明确近期没有可用记录。这是本地记忆路径的结果，不能据此评价模型情商。

主动草稿额外拦下第 4、6、9 次会话中无依据的活动描述。规则参考过基线输出，这组数据不能充当独立盲测。放行减少也会损失交流机会。第 5 次会话临时要求详细说明后，模型给了更长的回复，却反问是否练英语或编程，遗漏了刚说的面试语境。两组都没有逐字重复，仍然反复用“太好了”开头。首轮输出还触及长度上限。单次低比特量化实验无法证明自然度、个性化满意度或长期策略收益，未据此默认开启实验策略。

### 复现条件

使用 [Qwen2.5-14B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-14B-Instruct-GGUF) 的 Q2_K，两片文件按编号排列，SHA-256 分别为

- `e0f427dfb6f08f4f7334bcc24a061621beebb410881553db829241f4448201d5`
- `c6f14335ddbc1fd01822ebb752a8c736de1b665a921aac7e18a576aa6363fc00`

Python 3.12，llama-cpp-python 0.3.16，CPU 6 线程，ChatML，温度 0，种子 42，窗口 768，批量 64，关闭 mmap。普通对话每次上限 48 个生成 token，可能截断句子。此前 Q3_K_M 受内存限制中断，未纳入统计。没有调用 DeepSeek Flash 1214。

在仓库根目录安装项目开发依赖和本地推理依赖后，设置 MODEL 为第一片路径，两片置于同一目录。使用同一脚本和独立进程，先运行旧 src，再运行当前 src。不同硬件和推理构建可能导致生成差异。

```bash
git worktree add --detach ../cgk-base 17c39f1
PYTHONPATH=../cgk-base/src python examples/social_timeline.py "$MODEL" > base.jsonl
PYTHONPATH=src python examples/social_timeline.py "$MODEL" > candidate.jsonl
python examples/check_social.py base.jsonl candidate.jsonl
# 无模型时直接核验已提交记录
python examples/check_social.py docs/evaluation/social-14b-*.jsonl
```

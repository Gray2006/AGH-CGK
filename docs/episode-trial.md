# 事件记忆与长期反馈

在允许情感记忆的情况下，系统从限定的第一人称陈述中识别五种事件，即与朋友吵架、和好、家人团聚、同事抢功或支持。摘要保留当前感受及上一个不同感受对应的事件分类码，不保存姓名、原句或人物身份。无法判断两次提到的朋友是否同一个人，也不据此推断因果关系。新陈述没有对应事件时不会把旧事件套在新感受上。旧版资料可以读取，降级前请保留备份。隐私模式不写入，删除关系记忆也清理回滚快照。

对单一喜悦的表达，可通过“以后别总夸我”“以后可以和我一起庆祝”“以后恢复默认聊天风格”设置或重置偏好。一次性请求不更改长期选择。提示只影响生成方向，模型可能不遵循。

开启 longitudinal_feedback 后，如果同一基线下同方向的最近八条有效替换评价中，前四条至少三条正评、后四条不足三条，就将该替换标为 gain_lost，暂停自动选用。检查 expression_evaluation() 中的 substitution_vetoes 和 replacement_review 可以追踪原因。评价更正或记录退出有限窗口后会重新计算，不会改写模型参数。这是用户反馈复核，不是独立实验或因果检验。

[专项测试](../tests/unit/test_episode_trial.py)覆盖事件归属、私密模式、删除、偏好撤回和评价变更。[对照脚本](../examples/episode_trial.py)在模拟第 0、4、12、45 天重建会话，每次先恢复资料，再发送两条普通消息和一道本地回忆题。

## 14B 开发对照

[基线 3814f62](evaluation/episode-base.jsonl)和[候选 ad2e135](evaluation/episode-candidate.jsonl)各完成 12 步，分别调用模型 8 次。本地回忆均为零调用。使用 [Qwen2.5-14B-Instruct Q2_K 的同一对权重](social-learning.md)，种子 42、温度 0、每轮生成上限 64 token。模拟时间不等同于真实长期使用。

- 四次朋友回忆中，基线只描述感受，候选四次都包含吵架或和好。第 45 天仍能按先后顺序说出这两个事件，期间谈到家人和同事没有覆盖朋友的经历。
- 第 4 天写完报告，基线回答“那真是太好了，辛苦你的努力了。”候选回答“那真是太好了，希望你的报告得到好评。”第 45 天通过考试时，两组都以“太好了”开头。长期偏好改变了提示，仍不能保证消除惯用夸奖。
- 候选后三次回忆措辞完全相同。事件识别有改善，表达自然度未获独立验证。策略退步暂停使用的是构造反馈测试，这组模型对照没有真人评分。

复现时在同一目录使用两份源码，MODEL 指向第一片 GGUF。

```bash
git worktree add --detach ../episode-base 3814f62
PYTHONPATH=../episode-base/src python examples/episode_trial.py "$MODEL" > base.jsonl
PYTHONPATH=src python examples/episode_trial.py "$MODEL" > candidate.jsonl
```

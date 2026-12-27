# 跨会话表达、研究质量与反馈复核

- 纯回忆按时间顺序讲述用户以前报告的感受。简短偏好和连续追问会改变措辞。有限分类码可区分担心、委屈和期待。旧摘要无法恢复原话，降级前请保留旧资料副本。删除情感摘要也清空两轮临时上下文，避免带出旧内容。
- 开启 focused_context 后，省略练习主题时可从紧邻上一轮提取明确的面试、复试、考试或演讲类别。假设、转述和多目标不走这条路径。
- 开启 longitudinal_feedback 后，单一喜悦场景可参考最近 24 条记录中最近 3 次同类生成的开头，调整提示，并去掉可分离的重复感叹词。句内循环会产生 decoding_loop 警告，阻止该回复给表达策略加分，不追加调用。
- 对话式主动邀请允许“有兴趣交流一下吗”等措辞，仍拦截催促、虚构活动和重复片段。草稿不合格就放弃。
- 研究时，规范化后长于或等于 96 字符的正文若所有文档对的连续五字符集合交并比都达到 90%，会按重复处理。短文沿用精确检查。近六次已评估查询中同一备用模式连续两次失败，随后两个评估机会暂缓使用它。可通过 research_plan 的 gaps 查看 paused_lookups。多来源不能证明事实正确。
- replacement_review 中的 replication 把同一替换基线下最近 8 次有效反馈分成两组，每组 4 次。两组均至少 3 次好评才记为 repeated_gain，后组未达标而前组达标记为 gain_lost。撤销评价会重新计算。相邻评估可能共享样本，不构成因果证明。

[专项回归](../tests/unit/test_continuity_trial.py)覆盖记忆恢复、授权范围内的邀请、练习上下文、近似转载和反馈撤销。研究与策略测试采用可控来源及脚本反馈，未评估真实网络事实准确度或真人满意度。

## 模型对照方法

基线为 7631fee，所有时间均为模拟时间。使用 llama-cpp-python 0.3.16，CPU 6 线程，温度 0，种子 42。两组均开启聚焦、纵向反馈和对话式邀请。每次会话两轮模型回复、一次零调用回忆、一次主动草稿，消息只在内存捕获。

[14B 实验](../examples/practice_budget.py)沿用[上次权重](social-learning.md)和 92 天脚本，另在相同系统提示下将第五次练习请求的上限从 48 提到 192，比较原请求和补全主题后的请求。[16B 实验](../examples/continuity_trial.py)使用 DeepSeek-V2-Lite-Chat Q2_K，14 次会话跨 107 天。模型为混合专家架构，总参数规模不等同于单次激活规模。

在各自源码路径下运行同一脚本。D16 和 Q14 分别指向 16B 文件和 14B 第一片。

```bash
git worktree add --detach ../base-trial 7631fee
PYTHONPATH=../base-trial/src python examples/continuity_trial.py "$D16" > base16.jsonl
PYTHONPATH=src python examples/continuity_trial.py "$D16" > candidate16.jsonl
PYTHONPATH=src python examples/practice_budget.py "$Q14" extended.jsonl > candidate14.jsonl
```

## 实测结果

| 指标 | 14B 基线 | 14B 候选 | 16B 基线 | 16B 候选 |
| --- | ---: | ---: | ---: | ---: |
| 模型调用 | 30 | 30 | 42 | 42 |
| 本地回忆主题和最新感受命中 | 10/10 | 10/10 | 14/14 | 14/14 |
| 回忆附加固定免责声明 | 10 | 0 | 14 | 0 |
| 普通回复以“太好了”开头 | 5/20 | 2/20 | 0/28 | 0/28 |
| 主动邀请放行 | 3/10 | 7/10 | 0/14 | 0/14 |
| 第五次会话练习回复提到面试 | 否 | 是 | 否 | 是 |

14B 候选第 16 天与第 92 天重复了同一句会议邀请。第 5 次会话的[加长实验](evaluation/practice-budget.jsonl)另用两次推理，固定候选系统提示只替换用户请求。原请求引出了英语或写作澄清。补全主题后给出了研究职位、模拟问答、录像回看等步骤，仍触及 192 token 上限。未将加长实验混入上表。

16B 候选的演讲追问也接回了演讲，但面试回复只承诺给方案，未提供步骤。28 条普通回复里 25 条触及 48 token 上限，还出现中英文混杂和句内循环。新检测器标出 3 条循环，旧版没有这个警告，不能由警告数推断退化。主动草稿常偏题、重复或过长。两组均未放行，不能宣称主动交流在此模型上改善。低比特量化也可能影响表现。上述关键词、触发率与脚本反馈无法衡量真人自然度或长期收益。

14B 复用[上轮候选作为基线](evaluation/social-14b-candidate.jsonl)，[新候选](evaluation/continuity-14b-candidate.jsonl)重新运行。16B 使用 mradermacher/DeepSeek-V2-Lite-Chat-GGUF 的 Q2_K 文件，SHA-256 为 cd262360794c912bd86fbf69781049e2418de242bd692062876ff36554fff71e。[16B 基线](evaluation/continuity-16b-base.jsonl)中断后通过[分段脚本](../examples/segmented_trial.py)重新喂入前 7 次会话已保存的模型输出，核对前 28 行逐字节一致后继续推理。重复播放不计入调用。[16B 候选](evaluation/continuity-16b-candidate.jsonl)一次跑完。两边均用 6 线程、温度 0、种子 42。执行 `python examples/check_continuity_trial.py` 可离线复核。

# v1.2.0 开发验证

## 对话预算与记忆

向 RelationLayer 传入 generation_policy=DialogueGenerationPolicy(adaptive_limits=True)。默认关闭。简单问候最多 64 个输出 Token，明确要求短答的简单陈述或偏好短答用户的部分情绪自述最多 128。偏好完整回答、强烈情绪识别、逐字输出、带词义参考的请求与关键修复保留原上限。上限不会超过宿主指定值。generation_control 中的 output_limit 记录首轮上限，实际消耗仍看 llm_tokens。

在开关启用且经济模式开启时，若双方均为寒暄、唯一问题是短回复重复，可省略一次风格重写。回归用例在此前两次回复均为“早安！”时输入“你好”，模拟模型首次仍回复“早安！”，调用从两次降到一次。输出上限变化不等于计费节省。旧实验快照缺少新开关时按关闭处理，开启后标识不同。

同一实例的本地编码缓存按实际输入的前 800 字符复用，最多 24 项。提供者更换、遗忘和隐私模式清理时失效。若同一编码器原地更换权重，请调用 layer.semantic.clear()。不复用完整生成回复。后台仅合并同轮重复主题的登记，原始资料仍逐条参与验收。

## 工程事实核实

在 TaskLedger.resolve 和 knowledge_gaps 上指定 require_verified=True。只有自述时，当前值留空并产生 unverified 问题。宿主可据此寻找独立反例，核验后通过 ingest 写入来源不同的 verified 记录。不同值有冲突时优先解决冲突。证据过期或撤回后重新判断。verified 由宿主授予，框架不会自行证明来源独立，也不会自动联网。

## 迁移与再实验

向 TaskLedger.compose 传入 transfer=[Pipeline(("strip",))] 等候选，仍须在 operations 中明确允许每一步。最多 64 个来源方案，每个至多三个不重复操作，仅适用于无依赖约束的枚举。来源须有匹配失败、两轮通过且监测正常。先试原方案，再尝试前后各加一个操作，最后恢复常规顺序并跳过已试组合。共享原搜索预算，错误的迁移先验可能挤占其他候选机会。目标仍须独立 review。

合成实验用 pcb 与 python 两个目标。给定两个候选的预算，常规枚举未找到解，迁移先尝试 strip 并记录反例，第二次找到 decode、strip 的组合。来源暂停后不再优先尝试。这里只验证搜索顺序和样本隔离，未做真实工程质量或模型盲评。

运行专项回归可用以下命令。

```sh
python -m pytest tests/unit/test_dialogue_generation_policy.py tests/unit/test_evolving_tasks.py tests/unit/test_background.py tests/unit/test_policy_trial.py
```

## 本地抽测

与 v1.1.0 对照，SQLite 已有一个未到期的作业，本地 JSONL 含 5000 条同主题资料，每轮仍读取并校验全部内容。每组五次 tick，七组单次均值的中位数从 16.07 ms 降到 13.97 ms。此结果针对重复主题密集的空闲轮询。重跑 domain_transfer.py，BoardPhase、Python 与资料导入的格式恢复各通过 8/8，治理调用合计 112 次。

## 发布前后台减负

以开发提交 5149cb3 为对照，在同一 Linux 实例用七个独立 Python 进程测量导入 background.Worker 的中位数，导入耗时从 241.14 ms 降至 35.88 ms，导入后的进程峰值常驻内存从 26.57 MiB 降至 11.88 MiB。学习依赖在实际使用时加载，以上结果仅覆盖启动阶段。

沿用前述 5000 行同主题样本，每组五次、七组取中位数，预热后空闲轮询从 11.49 ms 降至 0.34 ms。每轮仍读取文件并校验内容摘要与规则，最多复用 256 个有效主题名，不缓存原文、作业状态或验收结果。任务到期、队列缺项或资料变化时走完整解析流程。两轮基准在不同时间运行，宜仅比较各轮内部数据。

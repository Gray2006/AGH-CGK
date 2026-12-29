# v1.1.0 接入与实验报告

## 从文本到有来源的事实

```python
from pathlib import Path
from agh_cgk.tasks import TaskLedger
from agh_cgk.semantics import extract

ledger = TaskLedger(Path("project.sqlite"))
events = extract("我之前一直在上海工作，去年去了深圳，现在准备去杭州。", "session-1", 1)
ledger.ingest("demo", events)
print(events)
print(ledger.knowledge_gaps("demo", as_of=1))
ledger.retract_source("demo", "session-1")
```

上海属于历史，深圳的工作关系待确认，杭州属于计划。时间由调用方传入，保持同一时钟和单位。提取器只支持部分中文表达，不会自动解析任意相对日期。偏好被明确撤回或行为发生变化时，启用笔记功能的宿主可更新旧笔记。电源板输入电压按自述保留，工程验证仍须单独完成。

工具、文档和模型也可以提供 Statement。用 subject、relation 和 condition 标识单值槽，另附 cause、source、at、until、status 与 evidence。仅在实际验证后标记 verified。宿主在写入前负责授权、脱敏和来源审核。history 保留演化记录，resolve 按时间查询。knowledge_gaps 可通过 required 指定缺失关系，针对冲突、过期、待确认和缺失信息生成问题。宿主决定是否查询外部来源及预算。

## 监测迁移与执行

读取 performance 的 state。monitor 的返回值现在可能为 None，不能用默认候选填补空值。

|状态|条件与动作|
|---|---|
|rollback|最近六次中至少两次只有旧策略成功，优先回滚|
|research|连续六次双方失败，关闭该版本对的监测并停止推荐|
|pause|候选连续三次失败，暂停推荐，可继续离线监测|
|continue|其余情况沿用候选|

进入 research 后，用 research_questions 获取调查问题。在新发现集上调用 record，strategy 指向旧基线，after_failure_of 指向失效候选。至少提供两次同类失败和一次通过的对照。relearn 仅搜索宿主提供的操作，最多使用最近 64 条对应记录。候选仍需用新 ID 和两轮独立样本复核。样本 ID 去重无法发现换名的重复内容，宿主应按内容分组留出。

execute 接收 FrameworkRun 和两个不同的 ToolSpec，分别执行暂存操作和验证。两次调用各自接受治理检查。宿主负责验证逻辑的独立性、提交与撤销。中断或拒绝后保留样本占位，先人工核对副作用，避免重复执行。项目整体删除会清除占位。

## 实验范围与复现

使用 Gray2006/board-phase 的 f60d98e0148ba45456906cc7c90d998549a6e6cb，按原工程配置解析依赖。在已安装本项目的环境运行以下命令，BOARDPHASE 指向该仓库根目录。

```sh
PYTHONPATH="$BOARDPHASE" python examples/boardphase_validation.py "$BOARDPHASE/corpus"
PYTHONPATH="$BOARDPHASE" python examples/domain_transfer.py "$BOARDPHASE/corpus"
```

原验证覆盖 30 份材料、1228 个器件和 3777 条边。修正缩进与列表符号后，两轮复核从 0/8 提升到 8/8，后续 16 份监测通过。

迁移实验给输入每行人工加一层 Markdown 引用。先用 BoardPhase 发现去引用策略，再迁到本仓库 Python 源文件与文档构造的 JSONL。三组分别留出两轮各四份，原解析各通过 0/8，处理后各通过 8/8，共 112 次受治理调用。仅验证同类输入污染下的解析恢复，未测试电路正确性、程序修复或资料结论质量。CI 对迁移示例使用模拟板卡解析器。

对 docs/evaluation/grounded-35b-*.jsonl 中三组历史回答逐条调用 detail_checks，39 条未触发新增告警。给定的马拉松观众与半年备赛两条虚构描述均能拦截。检查依赖局部词语和数量证据，可能误报或漏报。历史回放无法估计独立虚构率。

本次没有可用模型服务，未运行新推理或真人盲评。接入本地兼容端点后可分别运行下面两组命令。时间线为模拟会话，真实长期表现仍需另行验证。

```sh
python examples/grounded_replay.py --local-model "$MODEL" --port 8000 > base.jsonl
python examples/grounded_replay.py --local-model "$MODEL" --port 8000 --candidate > candidate.jsonl
```

## 发行前性能抽测

以合入主分支品牌图后的同版代码为基线。对单个 SQLite 槽位写入同来源、时间戳 0 至 2047 的连续修订。按每批 64 条重复导入全部记录，五次中位数从 24.53 ms 降至 18.56 ms。每轮查询十次，取五轮单次均值的中位数。查询时间点 99 从 8.00 ms 降至 0.74 ms，查询 2047 从 8.68 ms 降至 7.94 ms。结果依赖硬件与历史分布。

以空 DialogueMemory 调用 prompt，输入“那输入呢？”并传入六组 term 为“参数i”、definition 为“电压i伏”的字典，i 从 0 到 5。用 js-tiktoken 的 o200k_base 对完整提示编码，136 降至 113 Token。仅测输入，未计模型生成。HTTP 层使用紧凑 UTF-8 仅减少传输字节，不计入 Token 收益。

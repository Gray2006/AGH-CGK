# AGH-CGK 1.0.0 通用任务接入

这条开发线把 0.18.0 草稿的任务能力纳入 1.0.0。版本号标识 Python 接口的兼容承诺，不代表已达到通用人工智能。正式发布状态见 GitHub Releases。

## 最小实验

以下示例只需要已安装的 agh-cgk。验证一个导入器在不同分隔符、空白和输入长度下能否还原原始字段。所有输入均由示例生成。

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.experiments import Design
from agh_cgk.tasks import TaskLedger

design = Design((("sep", (",", ";")), ("space", ("", " ")), ("size", (1, 8))))


def check(case):
    expected = ["A" * case["size"], "B"]
    text = (case["sep"] + case["space"]).join(expected)
    return [token.strip() for token in text.split(",")] == expected


with TemporaryDirectory() as directory:
    db = TaskLedger(Path(directory) / "demo.sqlite")
    effects = db.experiment("demo", "import", "reader-v1", "fixture-a", design, check)
    assert any(row.axis == "sep" and row.losses == 4 for row in effects)
```

## 接口与恢复

- `agh_cgk.tasks` 提供 Task、Fact、TaskLedger。项目事实、策略发现、配对复核、监测和探索的约束见[任务手册](general-tasks.md)。每个用户单独建库。数据库明文存储，宿主管理授权与备份。升级前先关闭旧进程并备份数据库。新增表在第一次连接时创建，不删除旧数据。旧版软件不认识新增监测和策略表，回退时应恢复升级前备份。
- `agh_cgk.composition` 提供 Contract、Pipeline、SearchResult、subgoals。`agh_cgk.exploration.Experiment` 表示整数实验建议。所有建议均须由宿主检查预算和操作权限。
- `agh_cgk.experiments` 提供 Design、Contrast、shared_effects。1 至 8 个轴，每轴 2 至 32 个不同的字符串或整数，最多 512 个组合。每轴首项是对照。先执行全对照和单轴变化，再执行多轴组合。单次 budget 默认 32，设为 0 读取已有结果。回调必须无副作用并返回布尔值，每个成功判分的样本独立提交。中断后使用相同参数继续。请串行调度，同一数据集版本应具有固定内容和判分标准。
- 样本 ID 由数据集 ID 与有序的参数映射生成，不含策略 ID。跨策略比较用独立目标，禁止通过重命名复用留出数据。项目级 forget 清除该项目的事实、结果、复核、监测和成本。host 回调、原始工程与外部备份由调用者管理。
- 1.x 对上述公开类型、TaskLedger 公开方法及返回字段保留兼容性。私有函数、示例、实验阈值和策略排序可能调整。事件契约保持 agh-governance-contract/1.0。0.17 用户需留意来源多样性默认开启，单站聚合结果可能不再进入已验证记忆。

## 如何解释结果

Contrast 在其他因素相同的单元之间计算 gains、losses、ties 和 missing。存在缺项或改变结果的配对不足两次，方向为 insufficient。正负变化都有为 mixed。其余方向为 helps 或 hurts。shared_effects 取至少两个具名报告中方向一致的共同条件。调用者须保证数据集不同、单位一致、评估环境稳定。相同方向只描述已测范围，不能排除外部混杂因素，也不产生自动部署权限。

## 根据历史成本选择策略

用 record_costs 记录同批数据、相同判分且三种策略均已验证正确的调用次数。批次 ID 在项目内唯一。policy 按项目和任务族读取最近 16 批；前 4 批完成前推荐独立探索。候选必须至少赢 3 批，胜多于负，累计调用量更低。选择总调用量最低的合格模式，同分时优先自适应。返回的 transfer 可传给 next_experiment。必须先选择，再提交本批结果，避免使用未来数据。不同评估版本使用不同任务族 ID。

`python examples/policy_learning.py` 按固定种子回放三种已知分布，每类 100 批。每批 6 个合成阈值。运行三种方法建立配对记录，以下数字只统计各方案若单独执行的选点次数。

| 分布 | 独立 | 固定迁移 | 自适应 | 按历史预选 |
|---|---:|---:|---:|---:|
| 互异 | 7199 | 8750 | 7199 | 7199 |
| 共享 | 7200 | 4271 | 4970 | 4388 |
| 混合 | 7200 | 6289 | 6618 | 6340 |
| 合计 | 21599 | 19310 | 18787 | 17927 |

任务族已由宿主标注。实际收集上述三种策略的全量对照共用 59696 次选点，不能将回放收益等同为生产净节省。

## BoardPhase 外部集成

使用 [BoardPhase 固定提交](https://github.com/Gray2006/board-phase/tree/f60d98e0148ba45456906cc7c90d998549a6e6cb) 的 boardphase.workers.parse 和 corpus 目录，外部代码与材料均未打包。先安装本项目。在可信隔离环境中运行以下命令。

```bash
git clone https://github.com/Gray2006/board-phase.git ../board-phase
git -C ../board-phase checkout --detach f60d98e0148ba45456906cc7c90d998549a6e6cb
PYTHONPATH=../board-phase python examples/boardphase_validation.py ../board-phase/corpus
```

按目录名称排序的 30 份材料原始解析结果共 1228 条器件记录、3777 条连接记录。分别改变列表符号、缩进与换行符，生成每份 8 个输入。按整份材料隔离，前 6 份发现缩进和列表符号对结果的影响。宿主提供左对齐与替换星号两项操作，组合器选择先左对齐再替换。接着两轮各 4 份复核，最后 16 份监测。每份的全部变体都须保持原器件和连接列表才算通过。未处理时复核通过 0/8，组合后通过 8/8，后续监测通过 16/16。

这项实验针对生成格式扰动下的解析一致性。原解析结果用作对照，未独立审核网表、板卡设计、物理连通性或电气安全。多个工程材料也可能来自同一系列。CI 使用本地最小替身覆盖适配流程，真实 BoardPhase 验证需按上述命令单独运行。

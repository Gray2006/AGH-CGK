# 对话质量指标可选扩展

对话模块计算查询覆盖率与历史双字重叠率。评分、阈值、提示、会话历史与大小写规则继续使用原有 Python 代码。默认 DialogueQualityChecker 不导入 Rust 模块。原有调用方无需更改。

## Linux 开发验证

在专用 Python 3.11+ 环境中安装候选源码与项目依赖。另用 maturin 1.17.3、Rust 1.101.0 构建扩展。

```bash
(cd native/quality && maturin build --release --locked)
python -m pip install native/quality/target/wheels/agh_cgk_metrics_preview-*.whl
python -m pytest tests/unit/test_v071_quality.py tests/unit/test_rust_quality.py
```

如果更改 Cargo 的目标目录，请使用构建输出中显示的 wheel 路径。在新进程里显式选择检查器。

```python
from agh_cgk.user_relation.rust_quality import RustQualityChecker, available

print(available())
checker = RustQualityChecker()
print(checker.check(query="如何复验报告？", reply="加载原始清单后复验报告。"))
```

available() 只表示 v1 扩展已加载，单个输入仍可能回退。PyO3 入口保留最后三条历史，UTF-8 字节总计上限为 4 MiB。异常文本、不可用版本和不合法指标使用原有 Python 函数。扩展用 Rust 安全代码，仍须信任安装来源。进程级崩溃无法由 Python 异常处理恢复。

如需撤回，调用方切回原有检查器。不要中途丢弃正在使用的会话历史。卸载扩展并重启进程后，候选类也会使用 Python。该分支不发布到包索引，不升级既有数据库。

## 事件索引与记忆回放

使用 `agh_cgk.events.indexed.IndexedEventStore` 可选择带原生索引的事件库。签名校验由原事件库执行。Rust 在写入前预留位置，宿主确认签名事件写入成功后才提交索引。重复事件和降级事件释放预留位置。写入结果不明时，停止使用当前实例，重开并核验签名记录，再按原幂等键恢复。只在已签名的状态摘要一致时采纳原生记忆回放。退出候选路径可继续用原 EventStore 读取同一份记录。

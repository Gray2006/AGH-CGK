# 原生模块开发

`event_index` 是纯 Rust 库，负责事件位置预留、提交与取消，按类型维护有序位置。它不导入 Python、界面或模型 SDK。`quality` 依赖该库，负责 Python 接口和错误转换。宿主负责输入来源、调用权限和对外报告。这个拆分不修改存储格式，不自动启用扩展。
`event_index::reasoning` 按运行标识汇总推理步骤、最后一次检查点和延期位置。只传入标识与事件标记，内容由宿主读取，签名状态摘要不一致时回退到原回放路径。

## 独立验证

在仓库根目录使用稳定版 Rust 运行以下命令。第一条仅测试核心规则，无需安装 Python 或链接解释器。

```sh
cargo test --locked --manifest-path native/Cargo.toml -p event_index
cargo fmt --manifest-path native/Cargo.toml --all -- --check
cargo clippy --locked --manifest-path native/Cargo.toml -p event_index --all-targets -- -D warnings
```

## 集成验证

同一仓库的原生模块共用 `native/Cargo.lock`。在已安装项目依赖的隔离 Python 3.12 环境中运行 `python -m pip install ./native/quality`。双平台工作流位于 `.github/workflows/rust-core.yml`。模块内部版本独立于应用版本。调用方按 API 版本 1 检查兼容性，旧宿主可继续使用 Python 路径。

## 技能晋级检查

将 `DiversityGate(rust_preview=True)` 传给 `SkillGraph(diversity=...)`。Rust 在内存中按首次出现顺序统计词频、三元组、不同长度词组和话语标记。分词、熵、缓存与晋级阈值保留原逻辑。扩展缺失、返回非法计数或超出批量范围时回退。取消参数即可恢复原路径，无需修改已存技能或事件。

## 候选版自动选择

安装 quality 扩展后，DiversityGate 对 10000 至 1048576 个词元且阶数不超过 32 的文本自动使用原生统计。CGK_DISABLE_NATIVE=1 关闭自动选择。显式 rust_preview=False 或 True 优先。评分阈值和缓存逻辑不变。

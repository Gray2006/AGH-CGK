# 版本与发布

## 版本号来源

- 唯一真源：`pyproject.toml` 的 `[project].version` 与 `src/agh_cgk/__init__.py` 的 `__version__`，两者必须一致。
- 测试 `tests/contract/test_version.py` 校验二者一致且与 `CHANGELOG.md` 最新条目匹配。

## 语义化版本

按维护者的最新规则（2026-12-25）：**`x` 只在重大革命性突破/破坏性重构时变更；`y` 保留；
优化、重构、修 bug 一律只更新 `z`（patch）**。

| 变更 | 版本位 | 示例 |
|---|---|---|
| 重大革命性突破或破坏性变更 | x | 1.0.0 |
| 向后兼容的新能力（保留位，非优化/修复时使用） | y | 0.4.0 |
| 优化机制/通道、修 bug、补测试与文档（默认） | z | 0.3.1 |

当前版本：**0.4.0**。事件契约主版本仍为 `agh-governance-contract/1.0`（与 AGH 主库文档对齐）；
AGH-CGK 自身新增事件向后兼容，不改变既有事件字段语义。

## 发布流程

1. 更新 `pyproject.toml` 与 `__init__.py` 的版本号。
2. 在 `CHANGELOG.md` 顶部新增该版本条目（保持日期、要点、测试数量准确）。
3. 运行 `ruff check .`、`ruff format --check .`、`python -m pytest -q`（CI 零真实 Token）。
4. 提交并推送 main；CI 绿。
5. 打标签并推送：`git tag -a vX.Y.Z -m "AGH-CGK X.Y.Z" && git push origin vX.Y.Z`。
6. GitHub Release（可选）：标题 `vX.Y.Z`，正文引用 CHANGELOG 条目。

## 历史标签

| tag | 版本 | 日期 | 内容 |
|---|---|---|---|
| `v0.1.0` | 0.1.0 | 2026-12-23 | 初始版本：事件信封、预算适配、问题账本、检索/证据/记忆、推理、技能与租约、全局账本、用户关系、蒸馏 |
| `v0.2.0` | 0.2.0 | 2026-12-24 | P0–P4：真实 LLM、预算估算器、吞吐基准、框架适配、审计包 v2、洞察/HTML、P4 原型 |
| `v0.3.0` | 0.3.0 | 2026-12-25 | 论文/项目驱动优化：conformal 预算、RFC 6962 透明日志、注入防护、租约能力衰减、Distinct-n、密钥轮换 |
| `v0.3.1` | 0.3.1 | 2026-12-25 | 优化与修 bug：增量重放、LLM 重试配置、purpose 恢复、注入阻断事件、v2 审计包、QQ 非文本拒绝、日志轮转 |
| `v0.4.0` | 0.4.0 | 2026-12-25 | 文献驱动：推理链（树/自一致性/步级验证/符号规则/Least-to-Most/ReAct）、OCC 情感模拟与共情策略、拟人对话评分 |

## 兼容性约定

- `CognitiveEvent.schema_version` 主版本 1.x 可读旧事件；新增字段忽略即可。
- `EVENT_REQUIRED_FIELDS` 新增事件类型属于 minor；既有事件的必填字段不删不改。
- 新增可选参数/字段必须带默认值；删除或改语义必须升 major。

## 已知版本说明

- `0.2.0` 的 CHANGELOG 测试数为 174；之后补了 store/estimator/style 测试与本次 0.3.0 新测试。
- `0.1.0` 的测试数为 129。
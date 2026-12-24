# 隐私与审计分级

## 1. 原则

- **审 AI 不审用户情感**：审计对象是 AI 行为与治理合规；用户情感释放无限制、无评判。
- 最小化：默认只存哈希/脱敏摘要，不长期存情感原文。
- 透明可删除：用户可查看、导出、删除 Persona 画像；事件导出支持 `redact=True`。
- 危机协议硬约束不可绕过；硬审计事件任何模式不可关闭。

## 2. 模式（`AuditMode`）

| 模式 | 审计范围 | 用户原文 | 适用 |
|---|---|---|---|
| `strict` | 所有 AI 行为事件 + 危机 + 主动触达 + 更新租约 | 仅哈希/不存原文 | 高风险/专业支持辅助 |
| `balanced`（默认） | AI 行为事件与治理判决 | 脱敏摘要短期保留；用户可查看/删除 | 日常陪伴 |
| `privacy_only` | 仅本地硬审计事件；其余采样或关闭 | 不存原文 | 强隐私要求 |

## 3. 不可关闭的硬审计事件

`HARD_AUDIT_EVENTS`：`crisis.detected`、`crisis.escalated`、`boundary.violated`、
`budget.exceeded`、`update_lease.granted`、`aggregate.violation`。

`PrivacyPolicy.should_audit` 对以上事件在所有模式下返回 `True`；
对 `emotion.*` / `user.emotion.*` 返回 `False`（不作为审计对象）。

## 4. 脱敏实现

- `PrivacyPolicy.export_redaction` 递归替换敏感字段（`content`/`text`/`prompt`/`response`/`question`/`summary`/`user_emotion`/`emotion_text`）为 `[REDACTED]`。
- `EventStore.export(redact=True)` 将每个事件 `payload` 替换为 `{"redacted": true}`，签名替换为 `redacted`，只保留链头与事件类型等结构信息。
- `VerifiedMemory.export(redact=True)` 不含 `content`，只保留哈希、出处与版本。
- `PersonaGraph.view` 只输出 `value_hash`、证据边、置信度、版本；`export_redaction` 导出不含原文。
- 记忆/画像可 `delete()`；删除后读取抛 `MemoryRejected` / 从视图消失。
- 不记录密钥、token、证件号；哈希使用 SHA-256（本仓库 demo 密钥为测试常量，不得用于生产）。

## 5. 审计对象边界

- 进入审计的是：问题、检索计划与预算、证据哈希与签名、记忆哈希、推理原语与结构化输入输出、仲裁结果、
  技能版本与租约、治理判决、主动触达决策、渲染边界检查、风格标记、预算事件、危机/边界事件、聚合违规。
- 不进入审计的：自由文本 CoT、用户情感原文、模型隐藏推理。

## 6. 测试对应

- `tests/unit/test_user_relation.py::test_privacy_modes_and_hard_audit`
- `test_redaction_strips_sensitive_fields`
- `tests/unit/test_evidence_memory.py::test_redacted_export_has_no_content`
- `tests/tamper/test_tamper.py` 篡改检测

## 7. P0–P4 补充

- 真实 LLM 调用只记录 token 用量、模型名、时延与哈希；报告不含密钥，密钥只来自环境变量。
- `budget.calibration` 记录估算/实际 token 偏差；不含用户原文。
- 框架适配器只记录 `args_hash`/`result_hash`，不写工具实参原文。
- 洞察 HTML 报告只渲染事件类型、purpose 与脱敏后的 payload 摘要；`redact=True` 的 bundle 不含用户文本。
- 蒸馏实验的教师/学生文本只出现在实验脚本与报告摘要里，不进入 EventStore 的明文日志。
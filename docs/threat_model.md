# 威胁模型与边界

## 1. 资产

- 预算账本（AGH `Ledger` 与本仓库分用途上限）
- 事件流 / 审计日志（AGH `EventLog` 哈希链 + 事件签名）
- 证据与记忆的出处签名
- 技能版本链与 UpdateLease
- Persona 画像与用户隐私
- 治理状态机与冻结层

## 2. 威胁与控制

| 威胁 | 控制 | 测试 |
|---|---|---|
| 事件被篡改/替换 | HMAC 事件签名 + AGH 哈希链；加载时逐条验签 | `tests/tamper/test_tamper.py`, `tests/replay/test_replay.py` |
| 事件重放/重复执行 | `(session_id, idempotency_key)` 幂等；同体返回原事件、异体拒绝 | `tests/unit/test_events.py` |
| 未知事件偷偷生效 | 默认拒绝；降级模式不进入状态投影 | `tests/unit/test_events.py`, `tests/contract/...` |
| 篡改证据/记忆/画像 | 存储后改内容或签名 → `EvidenceRejected` / `MemoryRejected` / `PersonaRejected` | `tests/tamper/test_tamper.py` |
| 无预授权的外部动作 | 所有动作前 `LedgerAdapter.reserve`（purpose 预算 + max_tokens + TTL）；检索没有预留不执行 | `tests/budget/test_budget.py`, `tests/e2e_mock/...` |
| 预算超限/预算追加 | 分用途上限冻结；超限抛 `PurposeCapExceeded` 并记 `budget.exceeded`，不自动追加；AI 无修改预算入口 | `tests/unit/test_ledger_adapter.py`, `tests/budget/...` |
| 实际超预留 | AGH `Ledger.settle` 记 `over_reserved`，适配层转 `budget.exceeded` 通知 | `tests/unit/test_ledger_adapter.py` |
| AI 自批更新 | 审批者不得等于申请者，不得为 `agent:/ai:/model:/llm:`；T2 必须 human/formal；`system:cgk-verifier` 只在验证通过时可用 | `tests/governance/test_governance_gate.py`, `tests/unit/test_skills.py` |
| 越权变更范围 | scope 白名单；T2 拒绝；冻结层路径拒绝；`max_change` 超限拒绝 | `tests/unit/test_skills.py`, `tests/governance/...` |
| 技能提升绕过验证 | 未 verified 不可 promote；replay/contract 必须通过；用户可见时必须过多样性门 | `tests/unit/test_skills.py` |
| 数据/控制注入 | 检索结果必须签名+来源；污染/未知许可拒绝；失败步骤 defer；推理只记录结构化原语 | `tests/unit/test_evidence_memory.py`, `tests/e2e_mock/...` |
| 语料重复/风格漂移 | 多样性门（熵率、unique trigrams、vocab、repetition、discourse moves）；不达标拒绝提升 | `tests/unit/test_skills.py` |
| 点头/表演深度 | `StyleAuditor` 标记 `sycophancy.flagged`、`performative_depth.flagged` | `tests/unit/test_user_relation.py` |
| 利用脆弱状态过度打扰 | 主动触达必须有证据、预算引用、非脆弱状态、过治理门；危机协议单独强制 | `tests/unit/test_user_relation.py` |
| 隐私泄露 | 默认只存哈希/脱敏；`export(redact=True)` 不得含原文；用户可查看/导出/删除画像 | `tests/unit/test_user_relation.py`, `tests/unit/test_evidence_memory.py` |
| 审计被关闭 | 危机/边界/预算越界/UpdateLease granted/aggregate violation 在任何模式都审计 | `tests/unit/test_user_relation.py` |
| 跨会话聚合越界 | `GlobalLedger` 按时间窗检测 `AggregatePolicy` 超 cap，写 `aggregate.violation` | `tests/unit/test_global_ledger.py` |
| 跨会话权限放大 | 同会话多隐私模式取最严格；协调令牌必须 human 签发，否则拒绝 | `tests/unit/test_global_ledger.py` |
| 蒸馏退化/教师来源不明 | 教师必须 verified + provenance；数据集哈希；adapter lease；replay/多样性门 | `tests/e2e_mock/test_end_to_end.py` |
| QQ 自行触发主动对话 | `MockQQ.send(proactive=True)` 无 reply_to 抛 `PermissionError`；只收私聊文本 | `tests/e2e_mock/test_end_to_end.py` |

## 3. 信任边界

- 运行期唯一允许的 AGH 依赖面：`adapters/agh_adapter.py`（AST 契约测试）。
- 测试零真实 LLM/网络：源码里禁止 `requests`/`urllib.request`/`httpx`/`openai`/`socket`。
- 事件签名使用 HMAC（与 AGH 当前 `KeyRing` 能力一致）；HMAC 等价于网关与验证同机。
  生产应更换为 Ed25519 或外部 KMS，接口不变。
- 哈希链本地防篡改；对整份日志的截断/替换需要外部锚点，本仓库不声称解决（与 AGH 一致，留作可选加强）。

## 4. 非目标

- 不防操作系统/进程内攻击者（可同时改代码与内存状态）。
- 不替代 AGH 本地哈希链做跨仓库共识。
- 不对用户情感内容做评分、价值判断或商业用途；审计对象是 AI 行为。
# AGH-CGK：治理契约消费者说明

本文件是 [AGH GOVERNANCE_CONTRACT.md](https://github.com/Gray2006/AGH/blob/main/GOVERNANCE_CONTRACT.md)（版本 `agh-governance-contract/1.0`）的消费方说明，
说明 AGH-CGK 如何实现并验证该契约。契约本身只定义接口，不含 CGK 实现。

## 1. 依赖与隔离

- `pyproject.toml` 中 `agh-gestalt` 锁定 `Gray2006/AGH` 的固定 commit/tag。
- 唯一的 AGH 依赖面是 `src/agh_cgk/adapters/agh_adapter.py`；其余模块只从该适配层导入。
- `tests/contract/test_adapters_and_schema.py` 用 AST 检查：只有 `adapters/` 允许 import `agh.*`，
  且只允许公开模块（`agh.ledger` / `agh.contracts` / `agh.crypto` / `agh.audit` / `agh.eventlog` / `agh.governance` / `agh.arena`）。

## 2. purpose 预算

- 编码：`purpose:<purpose>:<principal>:<operation>`，与契约 1.2 一致。
- 默认分用途上限：exploration 15% / execution 50% / update 15% / proactive 5% / rendering 10% / distillation 5%。
- 上限是 `LedgerAdapter` 构造时冻结的值，AI 侧没有修改入口；超限抛 `PurposeCapExceeded`，写 `budget.exceeded` 事件，
  `action=human_requested|halted`，**不自动追加预算**。
- 预留幂等键：`<session_id>:<idempotency_key>:reserve`，结算键：`...:settle`。
- 预留 TTL 过期后由 `reclaim_expired()` 回收，不产生支出。

## 3. 事件信封与可重放

- `CognitiveEvent` 字段与契约第 2 节一致；`schema_version` 主版本锁 1.x，新增次版本与额外字段兼容，主版本不符拒绝。
- 签名：对「不含 `provenance.signature` 的完整事件 canonical JSON」做 HMAC-SHA256，`provenance.source_hash` 为 payload 哈希。
- 事件落在 AGH `EventLog` 哈希链上：每条 entry 的 payload 保存完整签名事件和该步 `state_digest`；
  重放时逐条重算，`check_recorded_digests()` 必须为空。
- 幂等：`(session_id, idempotency_key)` 作用域；重复同体返回原事件，异体抛 `IdempotencyConflict`。
- 未知事件默认拒绝（`UnknownEventError`）；`allow_unknown=True` 时降级记录到 `degraded.unknown` entry。

## 4. 治理门与 UpdateLease

- 只允许 scope：`prompt` / `workflow` / `threshold` / `skill` / `adapter`；其他直接 `scope_not_allowed`。
- 审批者不得是申请者本身或任何 AI 标识（`agent:` / `ai:` / `model:` / `llm:` 前缀或同名）。
- T2 只接受 `human:*`（`human_approved=True`）或 `formal:*` + `proof_hash`；AGH `GovernanceMachine` 的 `PendingApproval` 被转成拒绝记录。
- 冻结层写入通过 AGH `FrozenLayer.guard_write` 拒绝。
- 租约 TTL、agent/scope/candidate 匹配、`max_change` 上限逐项校验；T2 无批准、T1 无验证、已过期、越权范围全部拒绝并记录。
- 每次提升保留 `rollback_point`，回滚产生 `skill.rolled_back` 并恢复上一版本。

## 5. 证据、记忆、推理

- 证据经 AGH `ProvenanceGateway` 签发 `SignedEnvelope`，读取时用 `EnvelopeVerifier` 重新验签；内容/声明哈希不符或签名被改一律拒绝。
- 记忆带出处（evidence_refs + 签名 + content_hash），读取时重新验签；篡改返回 `MemoryRejected`。
- 推理程序只记录原语名、结构化输入/输出与哈希；渐进步骤链校验 `verify_chain`；
  高风险/高不确定性触发 `reasoning.deferred` 并路由 T1/T2。自由文本 CoT 不属于审计对象。
- 反证由 `Evidence.counter_evidence` 标记并保留。

## 6. 用户关系与隐私

- Persona 更新必须带 evidence_refs，`PersonaGraph` 验签、可查看、可导出（默认只输出哈希）、可删除。
- 主动触达经 `ProactiveGovernor`：必须有证据、预算引用、非脆弱状态、经 T0/T1 门；危机协议始终触发且记录最小化。
- 情感渲染需要 rendering 租约，输出经边界检查，写 `response.rendered`；情感不进入推理符号验证。
- 反谄媚/表演深度审计写 `sycophancy.flagged` / `performative_depth.flagged`，不惩罚用户。
- 审计模式 strict / balanced（默认）/ privacy_only；硬审计事件任何模式不可关闭；默认只存哈希/脱敏摘要。

## 7. 全局因果账本

- `GlobalLedger.ingest` 按事件幂等键去重合并跨会话事件；`AggregatePolicy` 按时间窗检测聚合越界（单位时间次数超过 cap），
  写 `aggregate.violation`。"每次调用合规、聚合越界"即可在此被发现。
- `CoordinationToken` 只能由 `human:*` 签发；无令牌时 `authorize()` 默认拒绝。
- 同一会话/地址出现多个隐私模式时取最严格值。

## 8. 与契约的对应检查表

- [x] 只通过适配层依赖 AGH 公开 API
- [x] 所有外部动作前 reserve、后 settle，purpose 编码符合契约 1.2
- [x] 分用途上限与 on_budget_exceeded 停止语义
- [x] 事件签名、哈希链、幂等、TTL、可重放
- [x] T0/T1/T2 路由与 AI 不可自批
- [x] UpdateLease 范围/TTL/回滚点/版本链
- [x] 证据/记忆验签与篡改检测
- [x] 硬审计不可关闭、脱敏导出、用户可删除画像
- [x] 聚合越界检测与协调令牌接口

## 9. 下一阶段新增的消费者能力（P0–P4）

- **真实 LLM 适配**：`adapters/llm_real/` 只在 `CGK_REAL_LLM=1` 时启用；OpenAI-compatible 与 Anthropic messages 两种后端。
  每次调用前 `reserve`（purpose 由调用方指定），记录真实 `usage` 并写 `budget.calibration`；不绕过任何预算/治理门。
- **预算估算器**：`BudgetEstimator` 按 `(purpose, model, task_type)` 分桶，冷启动用静态默认，历史用保守分位；
  只影响预留估计，不改变上限/预算，也不自动追加。
- **真实检索源**：`LocalCorpusRetriever` 读取本地 JSONL；检索结果仍须走 `EvidenceLedger.admit` 签名验签；
  重复/污染/未知许可被拒绝。
- **性能**：`EventStore.strict_sync` 默认同步严格；`append_many` 与逐条等价；多样性门缓存不改变阈值；
  `SkillGraph.promote_conditional` 允许先提升后异步复检，复检失败回滚。
- **框架适配**：`adapters/frameworks/` 只包装需要治理的工具调用（`framework.invoked`/`tool.called`/`tool.denied`），
  不替代框架编排；同一幂等键重试不重复扣费；工具无权避免预授权。
- **审计包**：`agh-cgk-audit-bundle/2.0`，带 JSON schema、事件计数、状态摘要、脱敏标记与可选外部锚点。
- **洞察**：`insights/` 只读取已签名的认知事件；HTML 报告只输出事件摘要，不包含用户原文（脱敏 bundle 不含）。
- **P4 原型**：形式上安全义务必须显式声明且未知义务 fail-closed；联邦审计用 Merkle 包含证明；
  QQ 桥接只处理私聊文本，主动消息必须来自 CGK 的 `proactive.triggered` 决策。
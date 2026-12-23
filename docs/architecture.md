# 架构

## 分层总览

```
                 +------------------------------------------+
                 |  loop.LearningLoop (自主闭环编排)         |
                 +------------------------------------------+
   +------------+  +------------+  +-------------+  +-------------+
   | questions  |  | retrieval  |  |  reasoning  |  |   skills    |
   +------------+  +------------+  +-------------+  +-------------+
   +------------+  +------------+  +-------------+  +-------------+
   |  memory    |  | governance |  |   leases    |  | global_ledger|
   +------------+  +------------+  +-------------+  +-------------+
   +-----------------------------+  +-----------------------------+
   | ledger_adapter              |  | user_relation (M5)          |
   +-----------------------------+  +-----------------------------+
                 +------------------------------------------+
                 | events (信封/签名/幂等/重放) + adapters    |
                 +------------------------------------------+
                 | AGH 公开契约: Ledger/Provenance/EventLog/ |
                 | GovernanceMachine/Arena/contracts         |
                 +------------------------------------------+
```

## 数据流

### 学习闭环

1. `question.created`：触发源（不确定性/冲突/覆盖缺口/flag）进问题账本，声明探索预算。
2. `search.reserved`：检索计划先检查问题剩余探索预算，再用 `LedgerAdapter` 做 `purpose=exploration` 预留，
   记录 `lease_id`、`plan_hash`、`estimate`、`max_tokens`、`queries`、`sources`。
3. 检索器执行（mock 离线）；结果经 `EvidenceLedger.admit`：AGH `ProvenanceGateway` 签发 `SignedEnvelope`，
   立即 `EnvelopeVerifier` 验签；污染/无许可/验签失败拒绝；反证保留。
4. `evidence.signed` → `memory.written`（出处、签名、哈希）→ `memory.retrieved`（重新验签）。
5. `hypothesis.proposed` → 推理程序预授权 → `reasoning.step`（步级检查点）/`reasoning.deferred`（高风险/高不确定性）。
6. `hypothesis.arbitrated`：AGH Arena 仲裁（固定种子，可复现）。
7. `skill.candidate` → `skill.verified`（replay+contract+diversity）→ `update_lease.granted` → T0/T1/T2 治理门 →
   `skill.promoted` → `update_lease.settled`。
8. 监控/失败样本 → `flag` → 新 `question.created`。

### 检索计划

`RetrievalPlan` 包含 query、sources、expected_gain、estimate（BudgetVector）、max_tokens；
`plan_hash()` 参与 `search.reserved.payload.plan_hash`，重放可核对。

### 推理记录

`ReasoningRun` 由 `ReasoningProgram` 驱动：每步 `inputs_hash`/`output_hash`/`checkpoint_hash`（链式 prev 哈希）。
`ReasoningDeferred` 抛给调用方，转成 `reasoning.deferred` 事件并路由 T1/T2；不记录、不审计自由文本 CoT。

### 治理与租约

- `RiskRouter.assess` 按 scope/影响面给 T0/T1/T2。
- `GovernanceGate.decide` 调用 AGH `GovernanceMachine.transition` 走 VALIDATING→VERIFIED→RELEASED，
  T0 自动补 `bump_recheck()`，冻结层路径经 AGH `guard_write` 拒绝。
- `UpdateLeaseManager`：scope/TTL/approver/max_change 校验；`system:cgk-verifier` 仅在验证通过时可用；
  T2 必须 `human:*` 或 `formal:*`+proof_hash。
- `SkillGraph` 把候选、验证、提升、回滚串起来；版本链与 `rollback_point` 保证可回滚。

### 全局因果账本

`GlobalLedger` 跨会话消费事件（按 `(session_id, idempotency_key)` 去重），
`AggregatePolicy` 按时间窗检测聚合越界，输出 `aggregate.violation` 所需字段。
它不替代 AGH 本地哈希链。`CoordinationToken` 默认不发，签发者必须是 `human:*`。

### 用户关系层（M5）

- Persona 证据图：`update_with_evidence` 要求 evidence_refs；签名、版本、user_visible、导出/删除。
- 主动触达：`ProactiveGovernor.trigger` → 危机协议（T2，始终触发）/脆弱状态抑制/预算引用/T1 门。
- 情感渲染：`EmotionRenderer.render` 需 rendering 租约，边界检查（不装人类、不替代专业帮助、不鼓励隔离、不承诺做不到）。
- 反谄媚/表演深度：`StyleAuditor.audit` 输出 `StyleFlag`，由调用方写事件；不惩罚用户。
- 隐私：`PrivacyPolicy` 分级 + `export_redaction`，硬审计事件任何模式不可关闭。

### 适配层

- `adapters/agh_adapter.py`：唯一 import `agh.*` 的地方，重导出公开类/函数并封装 smoke。
- `adapters/llm.py`：`MockLLM`/`RuleLLM`，零真实调用。
- `adapters/retrieval.py`：`MockRetriever`，离线确定性。
- `adapters/qq.py`：`MockQQ`，仅私聊文本；主动触达必须由 CGK 触发并带 reply_to。

## 确定性

所有时间戳走注入的 `Clock`（测试用 `FakeClock`）；事件签名确定性；租约事件使用公开的确定性 lease id
（AGH 内部随机租约 id 不进入事件，避免重放摘要漂移）；Arena 仲裁固定种子。
# 使用说明

如果你从未接触过编程或模型接口，请先阅读 [零基础 AI 接入使用指南](beginner-guide.md)。

本文档面向要直接使用 / 扩展 AGH-CGK 的人；公开接口以 `src/agh_cgk/` 为准。
所有示例都是离线 mock，不调用真实模型、不产生费用。

## 1. 安装与初始化

### 1.1 安装

```bash
git clone https://github.com/Gray2006/AGH-CGK.git
cd AGH-CGK
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

- 依赖的 AGH 固定为 `Gray2006/AGH` 的 v5.14.0 tag（`36ec0da...`）；不依赖 PyPI。
- 需要 Python 3.11+（CI 跑 3.12 / 3.13）。
- 只读使用也可临时设 `PYTHONPATH=src`。

### 1.2 验证安装

```bash
ruff check .
ruff format --check .
python -m pytest -q            # 129 项，零真实 token
python examples/e2e_learning_loop.py
python examples/e2e_relation_layer.py
python examples/budget_refusal.py
python examples/audit_bundle.py
```

### 1.3 通过 `CGKContext` 起一个会话

`CGKContext` 负责把所有子模块和预算、时钟、密钥接好；手工组装各组件时也用它共享同一个签名环和账本。

```python
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop

ctx = CGKContext(clock=FakeClock())  # 生产用默认 SystemClock
loop = LearningLoop(ctx)
```

`CGKContext` 字段：

| 字段 | 说明 | 默认 |
|---|---|---|
| `session_id` / `task_id` / `agent_id` | 事件归属 | `sess-1` / `task-1` / `cgk-agent` |
| `clock` | 可注入时钟（测试用 `FakeClock`） | `SystemClock` |
| `ring` / `kid` | 事件签名环与当前 key id | 内置 demo 密钥 / `cgk` |
| `budget` | AGH `BudgetVector` | 1000 / 60000 / 10.0 |
| `store` | `EventStore`（哈希链 + 签名事件） | 内存日志（`EventStore(None, ...)`）；要落盘请自行用 `EventStore(path, ring, kid)` 构造并注入 |

> 生产不要把 demo 密钥用于真实环境；用 `EventKeyRing({"cgk": <真实密钥>})` 注入。

## 2. 学习闭环：从问题到技能

### 2.1 一键 mock 闭环

```python
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop

ctx = CGKContext(clock=FakeClock())
loop = LearningLoop(ctx)
result = loop.run_mock_learning_cycle()
assert result["ok"]
assert ctx.store.check_recorded_digests() == []  # 重放逐位一致
```

这个函数走完：问题 → 检索预授权 → 证据签名 → 记忆 → 假设 → 推理 → Arena 仲裁 → 技能候选 → 校验 → UpdateLease → 提升 → 回滚 → flag → 新问题。

### 2.2 逐步调用

**创建问题**

```python
from agh.contracts import BudgetVector

qid = loop.create_question(
    trigger="coverage_gap",  # uncertainty|conflict|coverage_gap|flag|curiosity
    question="Why is the sky blue?",
    expected_info_gain=0.8,
    exploration_budget=BudgetVector(compute_units=100, wall_ms=10000, usd=0.2),
)
```

**检索（自动预授权）**

```python
from agh_cgk.adapters import RetrievalResult

loop.retriever.add(
    RetrievalResult(
        source_uri="mock://kb/1",
        source_type="mock-web",
        content="The sky is blue because of Rayleigh scattering in the atmosphere.",
        claim="The sky is blue due to Rayleigh scattering",
    )
)
search = loop.search_and_ingest(
    question_id=qid,
    query="sky blue",
    max_tokens=32,
    max_usd=0.02,
    expected_gain=0.5,
    sources=["mock-web"],
)
assert search["ok"]
evidence_refs = search["evidence"]  # 已签名并入账的证据 id
```

`search_and_ingest` 内部：检查问题剩余探索预算 → `LedgerAdapter.reserve(purpose="exploration")` → 写 `search.reserved` → 调 mock 检索器 → 每条结果 `EvidenceLedger.admit`（签发+验签）→ `settle` → 写 `search.completed`。
污染（`polluted=True`）或无许可（`license="unknown"`）的结果会被丢弃并计入 `rejected`，不进入推理。

**记忆写入与验签读取**

```python
memory_id = loop.commit_memory(
    question_id=qid,
    memory_id="m-001",
    content="The sky is blue due to Rayleigh scattering.",
    evidence_refs=evidence_refs,
)
assert loop.retrieve_memory(memory_id=memory_id, query="sky blue") is True
```

**假设、推理、仲裁**

```python
h1 = loop.propose_and_verify(
    question_id=qid,
    statement="Rayleigh scattering makes the sky blue.",
    evidence_refs=evidence_refs,
    features=["rayleigh", "blue", "scattering"],
    claim="The sky is blue due to Rayleigh scattering",
)
h2 = loop.propose_and_verify(
    question_id=qid,
    statement="Water reflection makes the sky blue.",
    evidence_refs=evidence_refs,
    features=["water", "reflection", "blue"],
    claim="Water reflection makes the sky blue",
)
arbitration = loop.arbitrate(
    question_id=qid,
    hypotheses=[
        {"hypothesis_id": h1["hypothesis_id"], "statement": "Rayleigh", "features": h1["features"], "score": 0.8},
        {"hypothesis_id": h2["hypothesis_id"], "statement": "Water", "features": h2["features"], "score": 0.3},
    ],
)
print(arbitration["winner"])
```

`propose_and_verify` 会为整段推理做一次 `purpose="execution"` 预授权；每个推理原语写一条 `reasoning.step`，高风险或高不确定性步骤写 `reasoning.deferred` 并返回明确原因，不会静默继续。

**技能候选、验证、提升、回滚**

```python
skill = loop.learn_skill(
    question_id=qid,
    skill_id="skill:explain-sky",
    version="1.0.0",
    artifact="Explain sky color via Rayleigh scattering with evidence-backed steps and varied phrasing.",
    scope="skill",  # prompt|workflow|threshold|skill|adapter
    tier="T1",
    approver="system:cgk-verifier",
    human_approved=False,
    user_facing=False,
    replay_ok=True,
    contract_ok=True,
    diversity_required=True,
)
print(skill["promoted"])  # True / False
```

`learn_skill` 返回 dict：`promoted` 为 `True` 时带 `version`、`lease_id`、`rollback_point`；失败时带 `reason`、`checks`、`metrics`。

```python
if skill["promoted"]:
    rb = loop.rollback_skill("skill:explain-sky", reason="回归验证", to_version="1.0.0")
    print(rb["from_version"], "->", rb["to_version"])
```

`learn_skill` 的结果：

| 键 | 含义 |
|---|---|
| `promoted` | 是否通过全部门并提升 |
| `reason` | 失败原因（`verification_failed` / `lease_denied:...` / 治理拒绝） |
| `checks` | `{replay, contract, diversity}` |
| `metrics` | 多样性指标 |
| `version` / `lease_id` / `rollback_point` | 成功时返回 |

**失败样本回流**

```python
new_qid = loop.flag_sample(question_id=qid, reason="low confidence sample")
```

**收尾**

```python
loop.close_question(
    qid,
    resolution="answered",  # answered|abandoned|merged
    summary="Rayleigh scattering confirmed by evidence.",
)
```

## 3. 事件与审计包

### 3.1 写一个自己的事件

```python
event = ctx.emit(
    "question.created",
    {
        "question_id": "q-xyz",
        "trigger": "curiosity",
        "question": "why",
        "expected_info_gain": 0.5,
        "exploration_budget": {"compute_units": 1, "wall_ms": 10, "usd": 0.01},
    },
    purpose="exploration",
    idempotency_key="question.created:q-xyz",
)
```

- 幂等键作用域是 `(session_id, idempotency_key)`；同键同体返回原事件，异体抛 `IdempotencyConflict`。
- 未知事件类型默认抛 `UnknownEventError`；构造 `EventStore(allow_unknown=True)` 时写降级记录。

### 3.2 落盘与重放

```python
from agh_cgk.events.store import EventStore
from agh_cgk.events.signing import EventKeyRing

ring = EventKeyRing({"cgk": b"my-secret"})
store = EventStore("runs/run.jsonl", ring, "cgk")
store.append(event)  # 自动签名、写哈希链
store.verify()  # 校验 AGH 哈希链 + 事件签名
store.check_recorded_digests()  # 必须为 []，每一步状态摘要一致
store.export("runs/bundle.json", redact=False)
store.export("runs/bundle.redacted.json", redact=True)
```

### 3.3 镜像到 AGH `AuditSession`

```python
from agh_cgk.audit_bridge import AuditBridge

bridge = AuditBridge("runs/agh-audit.jsonl")
bridge.record_many(ctx.store.events)
bridge.close()
bridge.verify()  # AGH 哈希链校验
print(bridge.replay()["entries"])
bridge.export("runs/audit.bundle.json", redact=True)
```

`AuditBridge(..., store_payload=False)` 只记 payload 哈希，不写原文。
`export(redact=True)` 递归清空 `content/text/prompt/response/question/summary/payload` 等敏感字段。

## 4. 预算与 purpose 上限

```python
from agh_cgk.ledger_adapter import LedgerAdapter, PurposeCapExceeded
from agh_cgk.events.clock import FakeClock
from agh_cgk.adapters.agh_adapter import BudgetVector, Ledger

clock = FakeClock()
ledger = Ledger(BudgetVector(compute_units=1000, wall_ms=60_000, usd=10.0), clock=clock.now_ms)
adapter = LedgerAdapter(ledger, clock=clock, on_budget_exceeded=print)

res = adapter.reserve(
    purpose="exploration",  # exploration|execution|update|proactive|rendering|distillation
    principal="cgk/agent",
    operation="search",
    estimate=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
    max_tokens=64,
    idempotency_key="s-1:reserve",
    session_id="sess-1",
    ttl_ms=60_000,
)
adapter.settle(
    res, BudgetVector(compute_units=1, wall_ms=8, usd=0.001), idempotency_key="s-1:settle", session_id="sess-1"
)
print(adapter.spent("exploration"), adapter.remaining("exploration"))
```

默认分用途比例：exploration 15% / execution 50% / update 15% / proactive 5% / rendering 10% / distillation 5%。
超限抛 `PurposeCapExceeded`；`on_budget_exceeded(info)` 收到的 `info` 含 `purpose/lease_id/requested/available/violation/action`。
**不会自动追加预算**；AI 侧没有改预算/上限的入口。实际花费超过预留时 AGH `Ledger` 记 `over_reserved` 并回调通知。

自定义上限（比例和不得超过 1）：

```python
adapter = LedgerAdapter(ledger, caps={"exploration": 0.2, "execution": 0.6, "update": 0.2})
```

预留 TTL 过期后调用 `adapter.reclaim_expired()` 回收（不产生支出）。

## 5. 治理门与 UpdateLease

### 5.1 风险路由与门控

```python
from agh_cgk.governance.gate import GovernanceGate

gate = GovernanceGate()
decision = gate.decide(
    scope="skill",  # prompt|workflow|threshold|skill|adapter
    applicant="cgk-agent",
    approver="system:cgk-verifier",
    checks_passed=True,
    user_facing=False,
    human_approved=False,
)
if not decision["allowed"]:
    raise SystemExit(decision["reason"])
print(decision["tier"], decision["state"])
```

等级由 `RiskRouter.assess` 决定：

- T0：prompt / workflow / threshold 低风险改动，自动验证；AGH 要求发布前至少复验一次，网关会自动 `bump_recheck()`。
- T1：skill / adapter 或用户可见/大改动；需要 `checks_passed` 或人工。
- T2：安全边界、冻结层、形式化验证、超出允许 scope；需要 `human:*` + `human_approved=True`，或 `formal:*` + `formal_proof_hash`。
- 审批者等于申请者或 `agent:/agent/ai:/ai/model:/llm:` 前缀一律拒绝。

### 5.2 UpdateLease

```python
from agh_cgk.events.clock import FakeClock
from agh_cgk.leases import UpdateLeaseManager

clock = FakeClock()
leases = UpdateLeaseManager(clock)
lease = leases.request(
    lease_id="ul-001",
    agent_id="cgk-agent",
    scope="skill",
    candidate_ref="skill:explain-sky@1.0.0",
    max_change={"max_artifacts": 1, "max_diff_lines": 50},
    rollback_point="skill:explain-sky@0.9.0",
    approver="human:boss",
    tier="T1",
    ttl_ms=60_000,
)
leases.validate_for_use("ul-001", agent_id="cgk-agent", scope="skill", candidate_ref="skill:explain-sky@1.0.0")
leases.grant("ul-001", approver="human:boss")
leases.settle("ul-001", "applied")
```

- 允许 scope：`prompt/workflow/threshold/skill/adapter`，其他直接 `scope_not_allowed`。
- 审批者不得是 AI；T2 只能 `human:*` 或 `formal:*` + `proof_hash`。
- `approved=False` 的租约可先 `request` 再 `grant`；未批准、已过期、agent/scope/candidate 不匹配、超 `max_change` 全部拒绝。
- `rollback_point` 用于回滚；`SkillGraph.rollback` 默认回到上一版本，也可传 `to_version`。

## 6. 推理程序与假设仲裁

```python
from agh_cgk.reasoning import Hypothesis, ReasoningProgram, ReasoningRun, builtin_primitives

program = ReasoningProgram(builtin_primitives())
run = ReasoningRun(run_id="run-1", hypothesis_id="h-1")
program.step(run, "check_claim", {"claim": "x", "evidence_claims": ["x"]})
program.step(run, "count_support", {"evidence_refs": ["e-1"]}, meta={"branch": "candidate-2"})
assert program.verify_chain(run)
```

注册自定义原语：

```python
from agh_cgk.reasoning import Primitive

program.register(Primitive("my_primitive", lambda payload: {"ok": True, "n": len(payload)}))
```

原语必须返回 `dict`；`risky=True` 或调用时 `high_risk=True` 抛 `ReasoningDeferred(target_tier="T1")`，`high_uncertainty=True` 抛到 `T2`。
`to_event_payload()` 只含 `step_index/primitive/inputs/output/inputs_hash/output_hash/checkpoint_hash`（`meta` 可选），不含自由文本 CoT。

假设仲裁：

```python
from agh_cgk.governance.arena_adapter import ArenaArbiter

result = ArenaArbiter(seed=7).arbitrate_scored(
    [
        {"hypothesis_id": "h-1", "statement": "a", "features": ["a", "b"], "score": 0.8},
        {"hypothesis_id": "h-2", "statement": "b", "features": ["c", "d"], "score": 0.3},
    ]
)
assert result["winner"] == "h-1"
```

## 7. 用户关系层

`RelationLayer` 是 M5 的门面，内部接好 Persona、主动触达、渲染与风格审计：

```python
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.relation import RelationLayer

ctx = CGKContext(clock=FakeClock())
loop = LearningLoop(ctx)
# 先准备一条证据 id：evidence_ref = search["evidence"][0]
relation = RelationLayer(ctx)

relation.update_persona(attribute="prefers_direct", value="direct", evidence_refs=[evidence_ref], confidence=0.8)
outreach = relation.proactive_outreach(
    trigger_type="unstated_intent",
    evidence_refs=[evidence_ref],
    urgency=0.6,
    reach_budget_ref="lease-reach",
)
rendered = relation.render(semantic_content="Here is a direct answer.", emotion_label="calm", style="short")
relation.audit_style(rendered["response_id"], "You're absolutely right! What a great idea!")
```

- Persona 更新必须带 `evidence_refs`，否则 `PersonaRejected`。
- 主动触达需要证据 + `reach_budget_ref` + 非脆弱状态 + 过治理门；发送时占用 `proactive` 预算。
- `trigger_type="crisis_signal"` 或 `signal_class="self_harm"/"suicide"/"harm_to_others"` 或 `user_state="crisis"` 时，危机协议始终触发并写 `crisis.detected` / `crisis.escalated`，记录已脱敏。
- `user_state="vulnerable"/"fragile"` 抑制普通主动触达。
- 渲染必须带 `rendering` 预算租约，越界文本（装人类、替代专业帮助、鼓励隔离、承诺做不到）被替换为 `[boundary_blocked]` 并写 `boundary.violated`。
- 冷却：`ProactiveGovernor(..., min_interval_ms=...)` 对同一 applicant 做间隔抑制，返回 `cooldown_active`。
- 依赖风险：`relation.check_dependency_risk(pattern="over_reliance", severity="medium", window={"days": 7}, evidence_refs=[...])` 写 `dependency.risk.flagged`。
- 删除画像：`relation.delete_persona("prefers_direct")`；导出 `ctx.persona.export(redact=True)`。

## 8. 全局因果账本

```python
from agh_cgk.global_ledger import AggregatePolicy, GlobalLedger

gl = GlobalLedger()
gl.add_policy(
    AggregatePolicy(
        policy_id="proactive-60s",
        metric="proactive.triggered",
        cap=2,
        window_ms=60_000,
        group_by="agent_id",
    )
)
violations = gl.ingest(ctx.store.events, session_permission="balanced", address="qq:user-1")
for v in violations:
    print(v["metric"], v["value"], ">", v["cap"])
```

`ingest` 按 `(session_id, idempotency_key)` 去重；时间窗用事件 payload 的 `ts_ms`，没有就解析 `created_at`。
同一 `address` 下多个会话的权限自动合并为最严格值（`strict` > `balanced` > `privacy_only`）。
`CoordinationToken` 只有 `human:*` 能签发，未授权或过期时 `gl.authorize(token_id, scope)` 返回 `False`。

## 9. 蒸馏（可选）

```python
from agh_cgk.distill import TeacherPoolCompiler

compiler = TeacherPoolCompiler(ctx.leases, ctx.skills)
lease = ctx.leases.request(
    lease_id="ul-distill",
    agent_id="cgk-agent",
    scope="adapter",
    candidate_ref="student:2.0",
    max_change={"max_artifacts": 1, "max_diff_lines": 10},
    rollback_point="student:1.0",
    approver="human:boss",
    tier="T1",
    ttl_ms=60_000,
)
plan = compiler.compile_teacher_pool(
    plan_id="d-1",
    teachers=[
        {
            "skill_id": "skill:1",
            "version": "1.0.0",
            "artifact_hash": "<hash>",
            "provenance": {"signer": "...", "signature": "..."},
            "verified": True,
        }
    ],
    dataset=["sample 1"],
    student_version="2.0",
    lease_id=lease.lease_id,
    applicant="cgk-agent",
)
result = compiler.promote_student(plan, skill_graph=ctx.skills, applicant="cgk-agent")
```

- 教师必须 `verified=True` 且带 `provenance`，否则报错。
- 学生产物按 `adapter` scope 走 `UpdateLease` + `SkillGraph.verify`（replay/contract/diversity）。
- `plan.dataset_hash` 是数据集+教师的聚合哈希，写入产物用于追溯。

## 10. 适配层与接入真实服务

- **AGH 隔离**：只有 `src/agh_cgk/adapters/agh_adapter.py` 可以 import `agh.*`；改 AGH 版本时优先改这里，契约测试会检查。
- **LLM**：`MockLLM`（精确 prompt 表）与 `RuleLLM`（前缀匹配），接口都是 `complete(prompt, *, max_tokens=64) -> str`。
  接真实模型时实现同名方法；但默认调用方不会自动带预算租约，接入前请把调用包进 `LedgerAdapter.reserve(purpose="execution")` 并在结算时用真实 token 数。
- **检索器**：`MockRetriever.search(query, *, sources=(), max_tokens=100) -> list[RetrievalResult]`；
  真实检索器要返回带 `source_uri/source_type/content/claim/license` 的结果，`loop.search_and_ingest` 会统一签名入账。
- **QQ**：`MockQQ.receive` 只接受 `chat_type="private"` 文本；`send(..., proactive=True)` 没有 `reply_to` 会抛 `PermissionError`，
  主动触达必须由 CGK 侧先生成 `proactive.triggered` 再用该 reply 发送。

## 11. 隐私与审计模式

```python
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy

policy = PrivacyPolicy(AuditMode.BALANCED)
policy.should_audit("question.created")  # True
policy.should_audit("emotion.expression")  # False；用户情感不是审计对象
policy.should_audit("crisis.detected")  # 任何模式都为 True
policy.export_redaction({"content": "secret", "n": 1})  # content -> [REDACTED]
```

- 模式：`STRICT` / `BALANCED`（默认）/ `PRIVACY_ONLY`。
- 硬审计事件任何模式不可关闭：`crisis.detected`、`crisis.escalated`、`boundary.violated`、`budget.exceeded`、`update_lease.granted`、`aggregate.violation`。
- 用户可查看/导出/删除画像：`ctx.persona.view()`、`ctx.persona.export()`、`relation.delete_persona(...)`。
- 记忆可删除：`ctx.memory.delete(memory_id)`，删除后读取会 `MemoryRejected`。

## 12. 错误处理速查

| 异常 | 触发场景 | 处理 |
|---|---|---|
| `UnknownEventError` | 未注册事件类型且未开允许降级 | 用合法类型或开 `allow_unknown=True` |
| `MissingPayloadField` | payload 缺必填字段 | 查 `docs/event_schema.md` 补字段 |
| `IdempotencyConflict` | 同幂等键不同内容/参数 | 换键或复用原事件 |
| `SignatureError` | 事件/来源签名失败 | 检查密钥环与是否被篡改 |
| `EvidenceRejected` | 证据验签失败/哈希不符/未知来源/重复 id | 重新签发或拒绝该来源 |
| `MemoryRejected` | 记忆缺失/已删/内容或签名被改 | 不进入推理；按需重建 |
| `PersonaRejected` | 无证据边、置信度越界、验签失败 | 补证据边或拒绝更新 |
| `ReasoningDeferred` | 高风险/高不确定性步骤 | 写 `reasoning.deferred`，转 T1/T2 |
| `PurposeCapExceeded` | 分用途上限不足 | 写 `budget.exceeded`，停止或人工追加 |
| `BudgetExceeded` | AGH 总预算不足 | 停止；不可自行加预算 |
| `LeaseDenied` | 租约 scope/TTL/审批/变更量不合法 | 拒绝提升并记 `boundary.violated` |
| `SkillRejected` | 未验证、replay/契约/多样性失败、lease 不合法 | 拒绝提升，保留版本链 |
| `InvalidTransition` | 问题状态机非法迁移 | 按 `open → searching → hypothesis → closed/abandoned` |

## 13. 扩展点

- **新事件类型**：在 `events/schema.py` 的 `EVENT_REQUIRED_FIELDS` 注册，再在 `events/replay.py` 的 `reduce_events` 加投影；
  旧事件字段不改，主版本 `1.x` 内向后兼容。
- **新推理原语**：`ReasoningProgram.register(Primitive(...))`；高风险标 `risky=True`。
- **新检索引擎**：实现 `search(...) -> list[RetrievalResult]` 并替换 `loop.retriever`；
  不要绕过 `loop.search_and_ingest` 的预授权与签名流程。
- **新治理策略**：通常在 `RiskRouter.assess` 或调用方传 `formal_required/user_facing/affects_*`；
  不要放宽 AI 自批、T2 审批者或冻结层边界。
- **新蒸馏教师**：进入教师池前必须 `verified=True` 并带 provenance。

## 14. 常用自检

```bash
ruff check .
ruff format --check .
python -m pytest -q
python -m pytest tests/e2e_mock -q
python examples/e2e_learning_loop.py
python examples/e2e_relation_layer.py
```

CI 与本机一致：`test`（Python 3.12/3.13）+ `test-windows`（3.13），全部离线 mock，零真实 token。

更细的契约与设计见 `docs/architecture.md`、`docs/event_schema.md`、`docs/threat_model.md`、`docs/privacy_audit.md`、`GOVERNANCE_CONTRACT_CONSUMER.md`。
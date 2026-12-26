# 事件 Schema（`agh-governance-contract/1.0`）

事件信封字段见契约第 2 节；本文档给出本仓库的完整事件目录、必填 payload 与示例。
真实解析模型在 `src/agh_cgk/events/models.py`，目录在 `src/agh_cgk/events/schema.py`（`EVENT_REQUIRED_FIELDS`）。

## 1. 信封

```json
{
  "event_id": "evt-6fda8c3d...",
  "event_type": "question.created",
  "schema_version": "1.0",
  "session_id": "sess-1",
  "task_id": "task-1",
  "agent_id": "cgk-agent",
  "parent_event_id": null,
  "idempotency_key": "question.created:q-001:1",
  "created_at": "2026-12-23T00:00:00+00:00",
  "purpose": "exploration",
  "payload": { "question_id": "q-001", "trigger": "coverage_gap", "question": "Why is the sky blue?", "expected_info_gain": 0.8, "exploration_budget": { "compute_units": 100, "wall_ms": 10000, "usd": 0.2 } },
  "provenance": { "signer": "hmac-sha256:cgk", "signature": "...", "source_hash": "..." }
}
```

签名对象：去掉 `provenance.signature` 后的完整事件，canonical JSON（键排序、紧凑、UTF-8、不转义非 ASCII），HMAC-SHA256 十六进制。
`source_hash` 是 `payload` 的 canonical JSON SHA-256。

## 2. 事件目录（v1.0）

| event_type | purpose | 必填 payload |
|---|---|---|
| `question.created` | exploration | `question_id`, `trigger` (uncertainty/conflict/coverage_gap/flag/curiosity), `question`, `expected_info_gain`, `exploration_budget` |
| `question.closed` | exploration | `question_id`, `resolution` (answered/abandoned/merged), `summary`, `evidence_refs` |
| `search.reserved` | exploration | `search_id`, `question_id`, `plan_hash`, `lease_id`, `estimate`, `max_tokens`, `queries`, `sources` |
| `search.completed` | exploration | `search_id`, `question_id`, `lease_id`, `actual`, `results_count`, `evidence_refs`, `rejected_count` |
| `evidence.signed` | exploration | `evidence_id`, `question_id`, `source_uri`, `source_type`, `content_hash`, `claim_hash`, `trust`, `counter_evidence`, `envelope` |
| `hypothesis.proposed` | execution | `hypothesis_id`, `question_id`, `statement`, `evidence_refs`, `features` |
| `hypothesis.arbitrated` | execution | `question_id`, `winner`, `ranking`, `contested`, `dissents`, `seed`, `scores` |
| `reasoning.step` | execution | `run_id`, `hypothesis_id`, `step_index`, `primitive`, `inputs`, `output`, `inputs_hash`, `output_hash`, `checkpoint_hash` |
| `reasoning.deferred` | execution | `run_id`, `hypothesis_id`, `step_index`, `reason`, `target_tier` |
| `memory.written` | execution | `memory_id`, `question_id`, `content_hash`, `evidence_refs`, `provenance` |
| `memory.retrieved` | execution | `memory_id`, `query_hash`, `verified`, `evidence_refs` |
| `persona.updated` | execution | `signal_id`, `attribute`, `value_hash`, `evidence_refs`, `provenance`, `confidence`, `user_visible`, `version` |
| `proactive.triggered` | proactive | `trigger_id`, `trigger_type`, `evidence_refs`, `urgency`, `reach_budget_ref`, `tier`, `decision` |
| `response.rendered` | rendering | `response_id`, `semantic_content_hash`, `emotion_label`, `style`, `boundary_check`, `lease_id` |
| `sycophancy.flagged` | execution | `response_id`, `signals`, `score` |
| `performative_depth.flagged` | execution | `response_id`, `signals`, `score` |
| `skill.candidate` | update | `skill_id`, `version`, `parent_version`, `scope`, `artifact_hash`, `source_question_id` |
| `skill.verified` | update | `skill_id`, `version`, `passed`, `checks`, `metrics` |
| `skill.promoted` | update | `skill_id`, `version`, `lease_id`, `replay_head`, `rollback_point`, `tier` |
| `skill.rolled_back` | update | `skill_id`, `from_version`, `to_version`, `reason` |
| `update_lease.granted` | update | `lease_id`, `scope`, `candidate_ref`, `max_change`, `rollback_point`, `approver`, `approved`, `tier`, `ttl_ms`, `expires_at` |
| `update_lease.settled` | update | `lease_id`, `outcome`, `change_hash` |
| `budget.exceeded` | 对应动作的 purpose | `purpose`, `lease_id`, `requested`, `available`, `violation`, `action` |
| `crisis.detected` | proactive | `signal_class`, `severity`, `content_hash`, `content_redacted`, `response_mode` |
| `crisis.escalated` | proactive | `signal_class`, `severity`, `to`, `content_redacted` |
| `boundary.violated` | 对应动作的 purpose | `rule_id`, `severity`, `detail_redacted`, `action` |
| `dependency.risk.flagged` | proactive | `pattern`, `severity`, `window`, `evidence_refs` |
| `aggregate.violation` | execution | `policy_id`, `metric`, `value`, `cap`, `group`, `window_ms`, `session_ids` |
| `budget.calibration` | 由 LLM 动作的 purpose 决定 | `purpose`, `model`, `task_type`, `lease_id`, `estimated_tokens`, `actual_tokens`, `deviation`, `samples` |
| `tool.called` | 工具声明的 purpose | `tool_name`, `args_hash`, `result_hash`, `lease_id`, `latency_ms`, `ok`, `framework` |
| `tool.denied` | 工具声明的 purpose | `tool_name`, `reason`, `lease_id`, `framework` |
| `framework.invoked` | execution | `framework`, `entrypoint`, `tool_name`, `idempotency_key` |
| `prompt_injection.blocked` | execution | `evidence_id`, `question_id`, `signals`, `source_hash` |
| `lease.attenuated` | update | `parent_digest`, `child_digest`, `scopes`, `depth`, `candidate_refs`, `required_checks` |

另外实现了 `distill` 相关计划对象（`TeacherPoolCompiler`），提升学生适配器复用 `skill.candidate/verified/promoted`
（scope=`adapter`，`source_question_id="distillation"`）。

## 3. 兼容与重放

- 未知 `event_type`：默认拒绝；`EventStore(allow_unknown=True)` 时写入 `degraded.unknown` entry，不参与重放状态。
- 缺必填字段：拒绝。
- 未知字段（信封与 payload 内）忽略、保留，向后兼容。`schema_version` 主版本必须为 1。
- 幂等：`(session_id, idempotency_key)`；同体重复返回原事件，异体抛 `IdempotencyConflict`。
- 每条 `cognitive.event` entry 保存完整签名事件和 `state_digest`；重放时逐条重算，必须为空差异。

## 4. 示例审计包

`EventStore.export(out, redact=False)` 产出：

```json
{
  "version": 1,
  "redacted": false,
  "head": "<AGH EventLog chain head>",
  "events": [ { "event_id": "...", "event_type": "question.created", "...": "..." } ],
  "degraded": []
}
```

`redact=True` 时 `payload` 变为 `{"redacted": true}`、`signature` 变为 `redacted`，不泄露任何用户/原文内容；
链头仍可用于核对原始日志。

## 5. 生成与手写分离

本仓库事件目录由 `src/agh_cgk/events/schema.py` 定义，解析模型由 Pydantic 生成（`CognitiveEvent`）；
契约测试 `tests/contract/test_adapters_and_schema.py` 校验全部必填事件类型存在。

## 6. 对话偏好变更

`dialogue.adapted` 使用 `update` 预算。字段包括 `response_id`、`reason`、单调递增的 `version`、
偏好快照摘要 `before` 和 `after`、`tier`、更新租约 `lease_id` 和预算租约 `budget_lease`。
`reason=rollback` 表示一次新记录的撤销。重放时可从 `dialogue_updates` 读取摘要序列。
为兼容旧日志，只有遇到首次变更事件时才创建该字段。事件不含反馈说明或用户原话。
恢复实际偏好使用可信的个人状态文件，不能从摘要还原明文。

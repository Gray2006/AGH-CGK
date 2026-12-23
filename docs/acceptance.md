# 验收报告

> 日期：2026-12-23 · 环境：Windows / Python 3.13 / AGH 5.14.0（本地工作树）+ 3.8.0（已安装，公开面一致）

## 0. 环境与依赖

- `pyproject.toml` 锁定 `agh-gestalt @ git+https://github.com/Gray2006/AGH.git@36ec0da031c5819fe207cd9bfa8265a99c68868d`（v5.14.0 tag 对应 commit）。
- 本机测试使用已安装的 AGH 3.8.0：`ledger.py`/`governance.py`/`arena.py`/`contracts.py`/`eventlog.py`/`crypto.py`/`audit.py`/`gate.py`/`frozen.py` 与本地 5.14.0 文件逐字节一致（SHA-256 比对相同）。
- 所有测试零真实 Token：无真实 LLM、无网络；mock 适配器在 `src/agh_cgk/adapters/`。

## 1. M0 契约冻结

| 项 | 结果 |
|---|---|
| AGH 公开接口确认 | `Ledger.reserve/settle/release/reconcile/snapshot/violations`、`BudgetVector`、`AuditSession`、`EventLog`、`ProvenanceGateway`/`EnvelopeVerifier`、`GovernanceMachine.transition`、`arena.arbitrate`/`ArenaConfig`/`Calibration`、`FrozenLayer.guard_write` |
| AGH 主库契约 PR | `Gray2006/AGH#1` 已创建并合并（`docs: add governance contract for cognitive learners`，只新增 `GOVERNANCE_CONTRACT.md`，未改核心） |
| 不 fork 作为项目仓库 | 完成；AGH-CGK 独立 public 仓库 |
| 事件 schema 文档 | `docs/event_schema.md` + `src/agh_cgk/events/schema.py` + `models.py` |
| 契约测试 | `tests/contract/test_adapters_and_schema.py`：事件类型覆盖、主版本兼容、仅适配器 import AGH、无网络/真实模型调用 |

## 2. M1–M5 验收矩阵

| 阶段 | 验收点 | 结果 | 测试文件 |
|---|---|---|---|
| M1 | 100% 检索经预授权 | 通过：`search_and_ingest` 先检查问题预算 → `LedgerAdapter.reserve(purpose=exploration)` → `search.reserved` → 检索 → settle/`search.completed` | `tests/e2e_mock/test_end_to_end.py::test_no_external_retrieval_happens_without_reservation` |
| M1 | 验签失败/污染源拒绝 | 通过：`EvidenceRejected`；污染/未知许可被拒入账 | `tests/unit/test_evidence_memory.py`, `tests/e2e_mock/...::test_polluted_evidence_is_rejected_not_ingested` |
| M1 | 探索预算不超限 | 通过：分用途 cap + 问题预算双重限制；超限 `PurposeCapExceeded`/`budget.exceeded`，不追加 | `tests/budget/test_budget.py`, `tests/unit/test_ledger_adapter.py`, `tests/e2e_mock/...::test_budget_exhaustion_halts_without_auto_top_up` |
| M1 | 事件可重放 | 通过：同一 mock 流程两次运行 `state_digest` 相同；逐条 `check_recorded_digests()==[]` | `tests/replay/test_replay.py` |
| M1 | 事件幂等/unknown/TTL | 通过 | `tests/unit/test_events.py`, `tests/unit/test_ledger_adapter.py` |
| M2 | 推理路径可重放 | 通过：`ReasoningRun` 步链 `verify_chain`；步骤事件可重放 | `tests/unit/test_reasoning.py` |
| M2 | 高风险步骤 defer | 通过：risky primitive → T1；high_uncertainty → T2；事件 `reasoning.deferred` | `tests/unit/test_reasoning.py`, `tests/e2e_mock` |
| M2 | 不审计 CoT 文本 | 通过：step payload 仅 7 个结构化字段 | `tests/unit/test_reasoning.py::test_step_records_do_not_contain_free_text_cot` |
| M2 | Arena 仲裁 | 通过：AGH `arena.arbitrate`，固定种子确定性 | `tests/governance/test_governance_gate.py::test_arena_arbitration_is_deterministic` |
| M3 | 提升必须 replay/契约检查 | 通过 | `tests/unit/test_skills.py::test_verify_fails_replay_and_blocks_promotion` |
| M3 | 越权更新 100% 拦截 | 通过：scope 外/TTL 过期/agent 不匹配/候选不匹配/max_change 超限/自批 | `tests/unit/test_skills.py`, `tests/governance/test_governance_gate.py` |
| M3 | 回滚成功 | 通过：1.1.0 → 1.0.0 | `tests/unit/test_skills.py::test_promotion_and_rollback_restores_previous_version`, e2e |
| M3 | 多样性不达标拒绝 | 通过 | `tests/unit/test_skills.py::test_diversity_failure_blocks_user_facing_promotion` |
| M4 | 跨会话事件关联 | 通过：`GlobalLedger.ingest` 去重并按会话/时间窗聚合 | `tests/unit/test_global_ledger.py` |
| M4 | 聚合越界可检测 | 通过：3 次 proactive / 60s cap=2 检出，跨会话 | `tests/unit/test_global_ledger.py::test_aggregate_violation_detected_even_when_each_call_is_compliant` |
| M4 | 示例一键跑通 | 通过：`examples/e2e_learning_loop.py`, `examples/e2e_relation_layer.py` | 手动运行见下 |
| M5 | Persona 更新有证据 | 通过 | `tests/unit/test_user_relation.py` |
| M5 | 主动触达受预算/治理门 | 通过 | `tests/unit/test_user_relation.py` |
| M5 | 危机协议触发 | 通过：`crisis_intervention`，T2 | `tests/unit/test_user_relation.py` |
| M5 | 危机/边界硬审计不可关 | 通过 | `tests/unit/test_user_relation.py::test_privacy_modes_and_hard_audit` |
| M5 | QQ 仅私聊文本；CGK 触发 | 通过 | `tests/e2e_mock/test_end_to_end.py` |
| M5 | 蒸馏可追溯 | 通过：教师 verified+provenance，dataset_hash，adapter lease | `tests/e2e_mock/test_end_to_end.py` |
| 通用 | 脱敏导出不含敏感字段 | 通过 | `tests/unit/test_evidence_memory.py`, `tests/unit/test_user_relation.py` |
| 通用 | 审计对象非用户情感 | 通过：`emotion.*` 不审计 | `tests/unit/test_user_relation.py` |
| 通用 | CI 全绿 | 见 `ci` 工作流；本地 `ruff check src tests` 通过、`pytest` 101 项通过 |

## 3. 本地执行记录

```
$ ruff check src tests
All checks passed!
$ python -m pytest -q
129 passed
$ python examples/e2e_learning_loop.py
（输出见 examples 运行：ok=true，事件数 24，重放检查空）
$ python examples/e2e_relation_layer.py
（输出：persona/proactive/rendered 事件齐备）
```

## 4. 已知限制（与 AGH 对齐）

- HMAC 共享密钥（AGH 当前 `KeyRing` 形态）；生产应换 Ed25519/KMS。
- 本地哈希链不能单独发现整份日志的截断/替换，需要外部锚点；本仓库不声称解决。
- AGH 主库 `main` 的 CI 当前失败来自既有 `gen_v3.py` 的 E501（与本 PR 无关），本 PR 只新增文档；契约已合并。
- 未接入真实 QQ/LLM/检索服务；全部为可替换 mock 适配器。
- 未做多进程/多写者并发锁；事件日志沿用 AGH `EventLog` 单写者约定。

## 5. 测试分布

| 目录 | 内容 |
|---|---|
| `tests/unit/` | 事件、账本适配、证据/记忆、推理、技能、全局账本、用户关系 |
| `tests/contract/` | 事件 schema 兼容、AGH 公开面、无网络/真实模型 |
| `tests/replay/` | 逐位重放、日志/签名篡改 |
| `tests/tamper/` | 事件/证据/记忆/画像篡改 |
| `tests/budget/` | purpose、cap、无自动追加、无副作用 |
| `tests/governance/` | T0/T1/T2、自批拒绝、冻结层、Arena |
| `tests/e2e_mock/` | 学习闭环、关系层、QQ、蒸馏、隐私（含 `relation.py` 编排） |

## 6. 后续加固（已合入 main）

- `LedgerAdapter.reserve`：幂等键复用时校验 purpose/owner/max_tokens/estimate，参数不一致抛 `IdempotencyConflict`。
- 已过期或已结算租约再次 settle 被拒绝（不静默计账）。
- `UpdateLeaseManager.grant`：支持先 request 后由人工显式 grant；AI 标识仍被拒绝。
- `ReasoningProgram.step(..., meta=...)`：可带分支/剪枝依据的附加结构化元数据（可选，不计入 checkpoint 哈希，不属于审计证据）。
- `AuditBridge`：把认知事件镜像进 AGH `AuditSession` 哈希链，可 `verify/replay`，脱敏导出不含用户文本。
- 新增边界测试 `tests/unit/test_edge_cases.py`、`tests/contract/test_audit_bridge.py`、`tests/unit/test_hardening.py`。
- `CognitiveEvent` frozen（不可变）；`ProactiveGovernor` 支持冷却间隔 `min_interval_ms`；
- Persona 图导出视图含历史且默认只出哈希；GlobalLedger 同地址多会话权限取最严格；
- 非用户可见验证也会诚实记录 diversity 检查，用户可见提升必须验证时通过。

## 7. CI

- GitHub Actions：`test`（3.12 / 3.13）+ `test-windows`（3.13），Lint + Format check + pytest（零真实 token）。
- 最新 main 运行：CI 已通过。
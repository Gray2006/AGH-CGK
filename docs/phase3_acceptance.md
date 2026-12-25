# v0.3.0 论文/项目驱动迭代验收

> 日期：2026-12-25 · 版本：0.3.0（维护补丁 0.3.1）· 测试：235 项 · CI：零真实 Token

## 1. 本次改进与依据

| 改进 | 依据 | 落地 | 测试 |
|---|---|---|---|
| 有限样本 Conformal 预算区间 | Angelopoulos & Bates 2023, arXiv:2107.07511 | `ledger_adapter/estimator.py`：`conformal_interval`、`conformal_estimate`；分位水平 `ceil((n+1)(1-alpha))/n` | `tests/unit/test_conformal_estimator.py` |
| RFC 6962 透明日志 | RFC 6962 Certificate Transparency | `federation/rfc6962.py`：域分离哈希、MTH、audit path、consistency proof、签名树头 | `tests/unit/test_rfc6962.py`（size 1..16 全组合） |
| 间接 prompt injection 防护 | OWASP LLM01:2025；Greshake 2023；Instruction Hierarchy 2024；CaMeL 2025 | `retrieval/injection.py`：`InjectionGuard` 准入前检查，`search_and_ingest` 拒收注入证据；`wrap_untrusted` / `InstructionHierarchy` | `tests/unit/test_injection_guard.py` |
| 租约能力衰减 | Macaroons（NDSS 2014）；Biscuit | `leases/attenuate.py`：只缩不放；`UpdateLeaseManager.attenuate` | `tests/unit/test_lease_attenuation.py` |
| Distinct-n 多样性 | Li et al. 2016, arXiv:1510.03055 | `skills/diversity.py`：`distinct_n` 与 `min_distinct_n` | `tests/unit/test_distinct_n.py` |
| 签名密钥轮换 | — | `EventStore.rotate_signing_key` | `tests/unit/test_key_rotation.py` |

## 2. 兼容性与边界

- 既有事件字段与语义不变；新增事件 `prompt_injection.blocked`、`lease.attenuated` 为 minor 增量。
- 多样性的默认 `min_distinct_n = 0.0`，不改变既有测试/行为；需要更严格时再开阈值。
- Conformal 区间为离线统计层，不修改预算上限、不自动追加；`conformal_estimate` 冷启动自动回退到历史/静态估计。
- 注入检测是规则/结构化筛查，不声称覆盖语义级攻击；未信任包装与层级说明作为纵深防御。
- RFC 6962 实现为单实例透明日志；跨实例 STH 交换/准入策略尚未实现（已标注为边界）。

## 3. 验证命令

```bash
export PYTHONPATH=src
python -m pytest -q          # 229 passed
ruff check . && ruff format --check .
python -c "from agh_cgk import __version__; print(__version__)"   # 0.3.0
```

## 4. 版本与标签

- 版本源：`pyproject.toml` 与 `src/agh_cgk/__init__.py` 均为 `0.3.0`，`tests/contract/test_version.py` 校验一致。
- 标签：`v0.1.0`（初始版）、`v0.2.0`（P0–P4）、`v0.3.0`（本次）。
- 流程见 `docs/versioning.md`。

## 5. 未纳入本次的后续方向

- AgentDojo 式在线注入基准与 CaMeL 式数据/控制流强制分离（目前为规则拦截 + 租约约束）。
- 透明日志跨实例 STH 交换与账本对账协议。
- 形式化验证从结构化义务扩展到 SMT/证明助手的实际对接（保持 fail-closed）。
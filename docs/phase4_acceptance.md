# v0.4.0 文献驱动迭代验收：逻辑思维链路、情感模拟与拟人对话

> 日期：2026-12-25 · 版本：0.4.0（维护补丁 0.4.1）· 测试：254 项 · CI：零真实 Token

## 1. 文献与落地

| 方向 | 文献 | 落地 | 测试 |
|---|---|---|---|
| 显式逻辑推理链 | Wei 2022 CoT；Wang 2022 Self-Consistency；Yao 2023 ToT；Besta 2023 GoT；Yao 2022 ReAct；Zhou 2022 Least-to-Most；Lightman 2023 Step-by-Step | `reasoning/chain.py` | `tests/unit/test_v04_reasoning_emotion.py` |
| 情感模拟 | Ortony 1988 OCC；Scherer 2001 CPM；Marsella 2010 Computational Models of Emotion | `user_relation/emotion.py` `Appraisal` + OCC 映射 | 同上 |
| 共情对话 | Liu 2021 ESConv；Rashkin 2019 Empathetic Conversation | `EmpathyPlanner`、`DialoguePlanner` | 同上 |
| 拟人对话与质量 | Zhang 2018 PersonaChat；Roller 2020 BlenderBot；Thoppilan 2022 LaMDA；Li 2016 Distinct-n；Sharma 2023 Sycophancy | `HumanLikenessScorer` | 同上 |

## 2. 新增 API 摘要

- `ThoughtTree.add_node / best_path_to / leaves / prune`；`StepVerifier.verify_all`；
  `self_consistency(samples)`；`apply_rules(facts, rules)`；`LeastToMost.run`；`react_trace`。
- `Appraisal(goal_congruence, agency, certainty, controllability, novelty, normative)`；
  `emotion_from_appraisal` → `EmotionAppraisalResult(label, intensity, policy, reason)`；
  `ExpressionPolicy(tone, pace, acknowledgement, ask_clarifying, avoid, boundary_note)`。
- `EmpathyPlanner.plan(appraisal)` → ESConv 风格策略；`DialoguePlanner.plan(intent, appraisal, persona_signals, max_sentences)`。
- `HumanLikenessScorer.score(text, persona_signals=...)` → `distinct_n/length_score/personalization/engagement/penalty/total`。
- `RelationLayer.appraise_and_plan(...)` 写 `emotion.appraised`、`dialogue.planned` 事件。

## 3. 边界

- 不把自由文本 CoT 作为审计对象；只记录节点、分支、投票、哈希。
- 情感模拟只生成表达策略（tone/pace/acknowledgement），不评价或存储用户情感内容；
  危机协议与硬审计仍在治理层，不能被情感策略绕过。
- 拟人评分是 AI 输出质量的离线代理，不作为用户评分、不做商业化。
- 规则型推理/情感映射是确定性的，不替代 LLM；真实 LLM 仍可在治理预授权下参与 `llm_verdict`。
- 未能在线复现的文献实验（如 LLM 裁判式拟人评估）未纳入；本版本只交付离线可审计部分。

## 4. 验证

```bash
export PYTHONPATH=src
python -m pytest -q          # 247 passed
ruff check . && ruff format --check .
python -c "from agh_cgk import __version__; print(__version__)"   # 0.4.0
```

## 5. 后续方向

- 把 `ThoughtTree` 接入真实 LLM 分支采样（仍走预算预留与 T1/T2 门）。
- 与真实 LLM 配对做拟人度人工评估/LLM 裁判校准（离线 CI 不依赖）。
- 将 OCC 评价向量与 Persona 证据图打通（仅加证据边，且用户可见可删）。

## v0.4.1 补丁（优化与修 bug）

- 学习闭环去重：`run_mock_learning_cycle` 委托 `run_learning_cycle`，单一实现、预算参数化。
- 零额外 Token 表达：`RelationLayer.express()` 本地完成 appraisal/plan/render，不发起 LLM 调用，仅走已有 rendering 租约。
- 更有人味：renderer 去除 AI 写作腔（英文/中文常见套话），新增 joy/sadness/anger/guilt/curiosity/satisfaction/gratitude 标签，
  可按 emotion 添加 acknowledgement 开场并收紧节奏；边界检查仍在 humanize 之前执行。
- 测试：`tests/unit/test_v041_humanize.py`（8 项）；全量 254 项通过。
- 版本规则：本次为优化/修 bug，按约定只更新 `z`（0.4.0 → 0.4.1）。
# 自主学习可靠性：接入与验收

## 重要的接口区别

- `run_mock_learning_cycle()` 是固定离线演示，用合成资料展示审计、技能提升、回滚流程，不能作为真实知识的来源。
- `run_learning_cycle(question=..., query=..., claim=...)` 是通用入口。必须提供问题、查询和待检查的断言；系统不会偷偷补入关于天空的示例知识。

```python
from agh_cgk.adapters.retrieval import MockRetriever, RetrievalResult
from agh_cgk.loop import CGKContext, LearningLoop

claim = "A queue removes elements in first-in first-out order"
retriever = MockRetriever([RetrievalResult("mock://demo/queue", "mock-web", claim, claim)])
ctx = CGKContext()
loop = LearningLoop(ctx, retriever=retriever)
result = loop.run_learning_cycle(
    question="How does a queue work?",
    query="queue",
    claim=claim,
)
assert result["ok"] and result["memory_retrieved"]
assert not result["skill_v1"]["promoted"]
```

这是一个合成资料示例，正式应用应提供可信检索器、显式来源范围和适当的预算。检索证据与待验证断言必须精确匹配；发现反证时放弃更新。如果设置 `use_llm=True`，模型需返回 SUPPORTED 才继续，否则放弃写入。来源签名和一致性检查只证明记录的出处和匹配关系，不代表独立的事实正确性或真实多源交叉验证。

## 技能迭代

只有应用配置 `ctx.skills.replay_checker` 和 `ctx.skills.contract_checker` 并传入技能 ID、版本、候选内容时，通用入口才尝试申请更新租约。由应用确定如何客观评价候选效果和安全性，两项检查不能由调用方的 True 参数覆盖。未成功启用的版本不可被选为回滚目标。普通对话不会执行任意技能文本或扩大权限。

## 对话

对于同时出现的情感线索，模型提示会给出不同的表达建议并容许混合感受；这不是对用户的诊断，也不是 AI 具备主观感受的证明。对明确提出离线使用的消息阻止自动检索；对声明为长期偏好的否定要求正确学习，并优先响应本轮最新请求。去重复机制对于包含日期、数字、金额、营业状态等敏感事实的草稿保留原文，避免仅因表达顺畅而接受改写。此启发式保护不保证所有任意语义改写的事实一致性。

## 回归验证

```bash
python -m pytest tests/unit/test_learning_reliability.py
python -m pytest
ruff check .
ruff format --check .
```

本次测试使用离线模拟模型和合成资料，无付费模型调用。Python 3.11 已纳入 CI 矩阵。真实模型质量评估、长期记忆巩固、多源事实核验、策略对照实验和后台学习仍属于后续优化范围；此分支不是 38 项 v0.9.0 计划的完整实现。

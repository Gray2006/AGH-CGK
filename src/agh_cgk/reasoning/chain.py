"""Structured reasoning chains: branching, self-consistency, step verification, symbolic rules.

Implements the structural parts (not free-text CoT) of Chain-of-Thought (Wei et al. 2022),
Self-Consistency (Wang et al. 2022), Tree/Graph of Thoughts (Yao et al. 2023; Besta et al. 2023),
Least-to-Most (Zhou et al. 2022), ReAct (Yao et al. 2022), and step-level verification
(Lightman et al. 2023). Only structured nodes / edges / votes / hashes are recorded; free text
is never audited as evidence.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import sha256_hex


@dataclass
class ThoughtNode:
    node_id: str
    primitive: str
    payload: dict[str, Any]
    output: dict[str, Any] = field(default_factory=dict)
    score: float = 0.0
    parent_id: str | None = None
    children: list[str] = field(default_factory=list)
    verified: bool | None = None
    checkpoint_hash: str = ""

    def to_event_payload(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "primitive": self.primitive,
            "parent_id": self.parent_id,
            "score": self.score,
            "verified": self.verified,
            "checkpoint_hash": self.checkpoint_hash,
            "output_hash": sha256_hex(self.output),
        }


@dataclass
class ThoughtTree:
    """Branching search state over an explicit program (Tree/Graph of Thoughts shaped)."""

    tree_id: str
    root_id: str = "root"
    nodes: dict[str, ThoughtNode] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)

    def add_node(
        self,
        *,
        node_id: str,
        primitive: str,
        payload: dict[str, Any],
        output: dict[str, Any],
        score: float = 0.0,
        parent_id: str | None = None,
        verified: bool | None = None,
    ) -> ThoughtNode:
        if node_id in self.nodes:
            raise ValueError(f"duplicate node_id: {node_id}")
        parent = self.nodes.get(parent_id) if parent_id else None
        checkpoint = sha256_hex(
            {
                "prev": parent.checkpoint_hash if parent else "",
                "node_id": node_id,
                "primitive": primitive,
                "payload": payload,
                "output": output,
            }
        )
        node = ThoughtNode(
            node_id=node_id,
            primitive=primitive,
            payload=dict(payload),
            output=dict(output),
            score=float(score),
            parent_id=parent_id,
            verified=verified,
            checkpoint_hash=checkpoint,
        )
        self.nodes[node_id] = node
        self.order.append(node_id)
        if parent is not None:
            parent.children.append(node_id)
        return node

    def best_path_to(self, node_id: str) -> list[str]:
        path: list[str] = []
        current = self.nodes[node_id]
        while True:
            path.append(current.node_id)
            if current.parent_id is None:
                break
            current = self.nodes[current.parent_id]
        return list(reversed(path))

    def leaves(self, min_score: float = 0.0, verified_only: bool = False) -> list[ThoughtNode]:
        out = []
        for node in self.nodes.values():
            if node.children:
                continue
            if node.score < min_score:
                continue
            if verified_only and node.verified is not True:
                continue
            out.append(node)
        return out

    def prune(self, keep: int, *, by_score: bool = True) -> list[str]:
        """Keep top-k leaves (by score or insertion order); returns removed node ids."""
        leaves = self.leaves()
        if by_score:
            ranked = sorted(leaves, key=lambda n: (-n.score, self.order.index(n.node_id)))
        else:
            ranked = sorted(leaves, key=lambda n: self.order.index(n.node_id))
        drop = ranked[keep:]
        removed: list[str] = []
        for node in drop:
            removed.append(node.node_id)
            if node.node_id in self.nodes:
                del self.nodes[node.node_id]
            if node.node_id in self.order:
                self.order.remove(node.node_id)
            if node.parent_id and node.parent_id in self.nodes:
                parent = self.nodes[node.parent_id]
                if node.node_id in parent.children:
                    parent.children.remove(node.node_id)
        return removed


@dataclass(frozen=True)
class ConsistencyVote:
    answer: str
    votes: int
    total: int
    confidence: float


def self_consistency(samples: list[str]) -> ConsistencyVote:
    """Majority vote over multiple reasoning samples (Wang et al. 2022)."""
    if not samples:
        raise ValueError("self_consistency requires at least one sample")
    counts = Counter(samples)
    answer, votes = max(counts.items(), key=lambda kv: (kv[1], -samples.index(kv[0])))
    total = len(samples)
    return ConsistencyVote(answer=answer, votes=votes, total=total, confidence=votes / total)


@dataclass
class StepVerifier:
    """Process-level verification of a thought node (Lightman et al. 2023 shape)."""

    verifier: Callable[[ThoughtNode], bool]

    def verify(self, node: ThoughtNode) -> bool:
        ok = bool(self.verifier(node))
        node.verified = ok
        return ok

    def verify_all(self, tree: ThoughtTree) -> dict[str, bool]:
        return {node_id: self.verify(tree.nodes[node_id]) for node_id in tree.order if node_id in tree.nodes}


@dataclass(frozen=True)
class SymbolicRule:
    rule_id: str
    premise: tuple[str, ...]
    conclusion: str
    weight: float = 1.0


def apply_rules(facts: set[str], rules: list[SymbolicRule], *, max_rounds: int = 8) -> list[dict[str, Any]]:
    """Forward-chaining over symbolic rules; returns derivation trace."""
    known = set(facts)
    trace: list[dict[str, Any]] = []
    for round_index in range(max_rounds):
        snapshot = set(known)
        pending: list[tuple[SymbolicRule, dict[str, Any]]] = []
        for rule in rules:
            if all(p in snapshot for p in rule.premise) and rule.conclusion not in known:
                pending.append(
                    (
                        rule,
                        {
                            "rule_id": rule.rule_id,
                            "premise": list(rule.premise),
                            "conclusion": rule.conclusion,
                            "round": round_index,
                            "weight": rule.weight,
                        },
                    )
                )
        if not pending:
            break
        for rule, item in pending:
            if rule.conclusion in known:
                continue
            known.add(rule.conclusion)
            trace.append(item)
    return trace


@dataclass
class LeastToMost:
    """Decompose a problem into ordered sub-problems, solve each then final answer.

    Solver callables receive the original problem and a list of prior sub-answers.
    """

    def run(
        self,
        *,
        problem: str,
        subproblems: list[str],
        solver: Callable[[str, list[str]], str],
    ) -> dict[str, Any]:
        answers: list[str] = []
        for sub in subproblems:
            answers.append(solver(sub, list(answers)))
        final = solver(problem, list(answers))
        return {"problem": problem, "subproblems": list(subproblems), "subanswers": answers, "answer": final}


def react_trace(
    *,
    observations: list[dict[str, Any]],
    action: Callable[[dict[str, Any]], dict[str, Any]],
    max_steps: int = 8,
) -> list[dict[str, Any]]:
    """ReAct-style loop: thought -> action -> observation, bounded steps.

    Each observation is a dict with a `thought` and optional `action` keys; the
    callable executes the action and returns an observation dict. No free text is
    persisted beyond the structured fields provided by the caller.
    """
    trace: list[dict[str, Any]] = []
    pending = list(observations)
    for index in range(max_steps):
        item = pending.pop(0) if pending else {"thought": "done"}
        action_payload = item.get("action")
        observation = action(action_payload) if action_payload is not None else {}
        trace.append(
            {"step": index, "thought": item.get("thought", ""), "action": action_payload, "observation": observation}
        )
        if action_payload is None:
            break
    return trace

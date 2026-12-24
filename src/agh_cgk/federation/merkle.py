"""P4 prototype: federated audit verification via Merkle inclusion proofs."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any


def _leaf_hash(data: str) -> str:
    return hashlib.sha256(("leaf:" + data).encode("utf-8")).hexdigest()


def _node_hash(left: str, right: str) -> str:
    return hashlib.sha256(("node:" + left + right).encode("utf-8")).hexdigest()


def merkle_root(leaves: list[str]) -> str:
    if not leaves:
        return "0" * 64
    level = [_leaf_hash(item) for item in leaves]
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        level = [_node_hash(level[i], level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def inclusion_proof(leaves: list[str], index: int) -> list[dict[str, str]]:
    if not leaves or index < 0 or index >= len(leaves):
        raise IndexError(f"leaf index out of range: {index}")
    level = [_leaf_hash(item) for item in leaves]
    proof: list[dict[str, str]] = []
    idx = index
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        sibling = idx ^ 1
        proof.append({"side": "right" if idx % 2 == 0 else "left", "hash": level[sibling]})
        level = [_node_hash(level[i], level[i + 1]) for i in range(0, len(level), 2)]
        idx //= 2
    return proof


def verify_inclusion(leaf: str, proof: list[dict[str, str]], root: str) -> bool:
    current = _leaf_hash(leaf)
    for step in proof:
        current = _node_hash(current, step["hash"]) if step["side"] == "right" else _node_hash(step["hash"], current)
    return current == root


@dataclass
class AuditStatement:
    """Claims signed by one CGK instance about its own bundle chain."""

    instance_id: str
    bundle_schema: str
    event_count: int
    head: str
    root: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "bundle_schema": self.bundle_schema,
            "event_count": self.event_count,
            "head": self.head,
            "root": self.root,
        }


def federate_bundles(bundles: list[dict[str, Any]]) -> dict[str, Any]:
    """Combine several instances' bundle heads into one cross-instance root."""
    leaves = [f"{b.get('bundle_schema', '')}:{b.get('head', '')}:{b.get('event_count', 0)}" for b in bundles]
    return {
        "instances": len(bundles),
        "root": merkle_root(leaves),
        "leaves": leaves,
    }


def verify_federation(bundles: list[dict[str, Any]], root: str) -> bool:
    return federate_bundles(bundles)["root"] == root

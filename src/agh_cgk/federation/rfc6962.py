"""RFC 6962-style transparency log Merkle tree (domain-separated hashes).

Implements Certificate Transparency's Merkle Tree Hash, audit path (inclusion
proof) and consistency proof exactly as specified in RFC 6962 §2.1, so proofs
can be checked by external CT tooling. Tree heads can be signed as Signed Tree
Heads (STH) with an EventKeyRing.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any


def leaf_hash(data: bytes | str) -> bytes:
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    return hashlib.sha256(b"\x00" + raw).digest()


def node_hash(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + left + right).digest()


def _largest_power_of_two_less_than(n: int) -> int:
    k = 1
    while k * 2 < n:
        k *= 2
    return k


def mth(leaves: list[bytes]) -> bytes:
    """Merkle Tree Hash over leaf hashes (empty tree = SHA256 of empty string)."""
    n = len(leaves)
    if n == 0:
        return hashlib.sha256(b"").digest()
    if n == 1:
        return leaves[0]
    k = _largest_power_of_two_less_than(n)
    return node_hash(mth(leaves[:k]), mth(leaves[k:]))


def merkle_root(items: list[str | bytes]) -> str:
    """Hex root for convenience (items are raw leaf data, hashed with leaf_hash)."""
    return mth([leaf_hash(item) for item in items]).hex()


def inclusion_proof(items: list[str | bytes], index: int) -> list[str]:
    if not items or index < 0 or index >= len(items):
        raise IndexError(f"leaf index out of range: {index}")
    return [h.hex() for h in _audit_path(index, [leaf_hash(i) for i in items])]


def _audit_path(m: int, leaves: list[bytes]) -> list[bytes]:
    n = len(leaves)
    if n == 1:
        return []
    k = _largest_power_of_two_less_than(n)
    if m < k:
        return [*_audit_path(m, leaves[:k]), mth(leaves[k:])]
    return [*_audit_path(m - k, leaves[k:]), mth(leaves[:k])]


def verify_inclusion(leaf: str | bytes, index: int, tree_size: int, proof: list[str], root: str) -> bool:
    """Verify a leaf at `index` is included in a tree of `tree_size` with `root`."""
    if index < 0 or index >= tree_size:
        return False
    if tree_size == 1:
        return len(proof) == 0 and leaf_hash(leaf).hex() == root
    fn = index
    sn = tree_size - 1
    r = leaf_hash(leaf)
    for p_hex in proof:
        try:
            p = bytes.fromhex(p_hex)
        except ValueError:
            return False
        if len(p) != 32:
            return False
        if fn % 2 == 1 or fn == sn:
            r = node_hash(p, r)
            while fn % 2 == 0 and fn != 0:
                fn //= 2
                sn //= 2
        else:
            r = node_hash(r, p)
        fn //= 2
        sn //= 2
    return sn == 0 and r.hex() == root


def consistency_proof(items: list[str | bytes], old_size: int, new_size: int) -> list[str]:
    """RFC 6962 consistency proof between two tree sizes over the same prefix."""
    if old_size <= 0 or new_size < old_size or new_size > len(items):
        raise ValueError(f"invalid sizes: old={old_size}, new={new_size}, items={len(items)}")
    hashed = [leaf_hash(i) for i in items[:new_size]]
    if old_size == new_size:
        return []
    return [h.hex() for h in _subproof(old_size, hashed, True)]


def _subproof(m: int, leaves: list[bytes], b: bool) -> list[bytes]:
    n = len(leaves)
    if m == n:
        return [] if b else [mth(leaves)]
    k = _largest_power_of_two_less_than(n)
    if m <= k:
        return [*_subproof(m, leaves[:k], b), mth(leaves[k:])]
    return [*_subproof(m - k, leaves[k:], False), mth(leaves[:k])]


def verify_consistency(old_size: int, old_root: str, new_size: int, new_root: str, proof: list[str]) -> bool:
    """Verify the RFC 6962 consistency proof between two signed tree heads."""
    if old_size <= 0 or new_size < old_size:
        return False
    if old_size == new_size:
        return old_root == new_root and len(proof) == 0
    if not proof:
        return False
    try:
        path = [bytes.fromhex(h) for h in proof]
        old_bytes = bytes.fromhex(old_root)
        new_bytes = bytes.fromhex(new_root)
    except ValueError:
        return False
    if any(len(h) != 32 for h in path) or len(old_bytes) != 32 or len(new_bytes) != 32:
        return False
    fn = old_size - 1
    sn = new_size - 1
    while fn & 1:
        fn >>= 1
        sn >>= 1
    if fn == 0:
        fr = old_bytes
        sr = old_bytes
        start = 0
    else:
        fr = path[0]
        sr = path[0]
        start = 1
    for c in path[start:]:
        if sn == 0:
            return False
        if (fn & 1) or fn == sn:
            fr = node_hash(c, fr)
            sr = node_hash(c, sr)
            while fn and not (fn & 1):
                fn >>= 1
                sn >>= 1
        else:
            sr = node_hash(sr, c)
        fn >>= 1
        sn >>= 1
    return fn == 0 and sn == 0 and fr == old_bytes and sr == new_bytes


@dataclass(frozen=True)
class SignedTreeHead:
    tree_size: int
    root_hex: str
    timestamp_ms: int
    signer: str
    signature: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "tree_size": self.tree_size,
            "root": self.root_hex,
            "timestamp_ms": self.timestamp_ms,
            "signer": self.signer,
            "signature": self.signature,
        }


def sign_tree_head(ring: Any, kid: str, tree_size: int, root_hex: str, timestamp_ms: int) -> SignedTreeHead:
    text = f"{tree_size}|{root_hex}|{timestamp_ms}"
    return SignedTreeHead(
        tree_size=tree_size,
        root_hex=root_hex,
        timestamp_ms=timestamp_ms,
        signer=ring.label(kid),
        signature=ring.sign_text(kid, text),
    )


def verify_tree_head(sth: SignedTreeHead, ring: Any) -> bool:
    return ring.verify_text(sth.signer, f"{sth.tree_size}|{sth.root_hex}|{sth.timestamp_ms}", sth.signature)

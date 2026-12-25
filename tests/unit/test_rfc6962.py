"""RFC 6962 transparency log: domain-separated Merkle, inclusion + consistency."""

from __future__ import annotations

import pytest

from agh_cgk.events.signing import EventKeyRing
from agh_cgk.federation import (
    consistency_proof,
    sign_tree_head,
    verify_consistency,
    verify_rfc_inclusion,
    verify_tree_head,
)
from agh_cgk.federation.rfc6962 import merkle_root


def test_empty_tree_root_is_sha256_of_empty_string():
    import hashlib

    assert merkle_root([]) == hashlib.sha256(b"").hexdigest()


def test_leaf_and_node_hashes_are_domain_separated():
    from agh_cgk.federation.rfc6962 import leaf_hash, node_hash

    leaf = leaf_hash("abc")
    assert leaf != node_hash(b"a" * 32, b"b" * 32)
    assert leaf_hash("abc") == leaf


def test_inclusion_proofs_verify_for_all_sizes_up_to_16():
    for size in range(1, 17):
        items = [f"event-{i}" for i in range(size)]
        root = merkle_root(items)
        for index in range(size):
            proof = __import__("agh_cgk.federation.rfc6962", fromlist=["inclusion_proof"]).inclusion_proof(items, index)
            assert verify_rfc_inclusion(items[index], index, size, proof, root), (size, index)
            assert not verify_rfc_inclusion(items[index] + "-tampered", index, size, proof, root)


def test_inclusion_rejects_wrong_index_or_truncated_proof():
    items = [f"e{i}" for i in range(7)]
    root = merkle_root(items)
    proof = __import__("agh_cgk.federation.rfc6962", fromlist=["inclusion_proof"]).inclusion_proof(items, 3)
    assert not verify_rfc_inclusion(items[4], 3, 7, proof, root)
    assert not verify_rfc_inclusion(items[3], 3, 7, proof[:-1], root)
    assert not verify_rfc_inclusion(items[3], 3, 7, proof, "0" * 64)


def test_consistency_proofs_verify_between_all_old_new_pairs():
    for new_size in range(2, 17):
        items = [f"event-{i}" for i in range(new_size)]
        new_root = merkle_root(items)
        for old_size in range(1, new_size):
            old_root = merkle_root(items[:old_size])
            proof = consistency_proof(items, old_size, new_size)
            assert verify_consistency(old_size, old_root, new_size, new_root, proof), (old_size, new_size)


def test_consistency_proof_detects_forked_history():
    items_a = [f"a{i}" for i in range(6)]
    items_b = [f"b{i}" for i in range(6)]
    old_root = merkle_root(items_a[:3])
    new_root = merkle_root(items_b)
    proof = consistency_proof(items_b, 3, 6)
    assert not verify_consistency(3, old_root, 6, new_root, proof)
    assert not verify_consistency(4, merkle_root(items_b[:4]), 6, new_root, proof)


def test_consistency_same_size_needs_same_root_and_empty_proof():
    items = [f"e{i}" for i in range(5)]
    root = merkle_root(items)
    assert verify_consistency(5, root, 5, root, [])
    assert not verify_consistency(5, root, 5, "0" * 64, [])


def test_signed_tree_head_roundtrip_and_tamper():
    ring = EventKeyRing({"cgk": b"secret"})
    sth = sign_tree_head(ring, "cgk", 5, "a" * 64, 123456)
    assert verify_tree_head(sth, ring) is True
    tampered = sth.__class__(sth.tree_size, "b" * 64, sth.timestamp_ms, sth.signer, sth.signature)
    assert verify_tree_head(tampered, ring) is False


def test_invalid_sizes_raise():
    items = ["a", "b", "c"]
    with pytest.raises(ValueError):
        consistency_proof(items, 0, 3)
    with pytest.raises(ValueError):
        consistency_proof(items, 3, 2)
    with pytest.raises(ValueError):
        consistency_proof(items, 2, 5)

"""P4 prototype: federated audit bundle verification (Merkle inclusion)."""

from .merkle import AuditStatement, federate_bundles, inclusion_proof, merkle_root, verify_federation, verify_inclusion
from .rfc6962 import (
    SignedTreeHead,
    consistency_proof,
    leaf_hash,
    node_hash,
    sign_tree_head,
    verify_consistency,
    verify_tree_head,
)
from .rfc6962 import (
    merkle_root as rfc_merkle_root,
)
from .rfc6962 import (
    verify_inclusion as verify_rfc_inclusion,
)

__all__ = [
    "AuditStatement",
    "SignedTreeHead",
    "consistency_proof",
    "federate_bundles",
    "inclusion_proof",
    "leaf_hash",
    "merkle_root",
    "node_hash",
    "rfc_merkle_root",
    "sign_tree_head",
    "verify_consistency",
    "verify_federation",
    "verify_inclusion",
    "verify_rfc_inclusion",
    "verify_tree_head",
]

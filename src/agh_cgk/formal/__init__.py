"""P4 prototype: formal verification gateway (structured safety invariants)."""

from .gateway import FormalVerifier, ProofResult, SafetyObligation

__all__ = ["FormalVerifier", "ProofResult", "SafetyObligation"]

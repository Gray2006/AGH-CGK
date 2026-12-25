"""UpdateLease: scoped write authorisation with approver, TTL and rollback point."""

from .attenuate import AttenuationDenied, Capability, attenuate, root_capability, verify_chain
from .lease import (
    ALLOWED_SCOPES,
    LeaseDenied,
    UpdateLease,
    UpdateLeaseManager,
)

__all__ = [
    "ALLOWED_SCOPES",
    "AttenuationDenied",
    "Capability",
    "LeaseDenied",
    "UpdateLease",
    "UpdateLeaseManager",
    "attenuate",
    "root_capability",
    "verify_chain",
]

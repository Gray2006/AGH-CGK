"""Capability attenuation for UpdateLease (Biscuit/macaroon style)."""

from __future__ import annotations

import pytest

from agh_cgk.events.clock import FakeClock
from agh_cgk.leases import LeaseDenied, UpdateLeaseManager
from agh_cgk.leases.attenuate import (
    AttenuationDenied,
    attenuate,
    root_capability,
    verify_chain,
)


def test_attenuation_can_narrow_limits_and_add_checks():
    root = root_capability(scopes=("skill",), max_artifacts=3, max_diff_lines=100, expires_at_ms=1000)
    child = attenuate(root, max_artifacts=1, add_checks=("replay", "diversity"))
    assert child.max_artifacts == 1
    assert child.max_diff_lines == 100
    assert set(child.required_checks) == {"replay", "diversity"}
    assert verify_chain([root, child])


def test_attenuation_cannot_widen_any_dimension():
    root = root_capability(scopes=("skill",), max_artifacts=1, max_diff_lines=10, expires_at_ms=1000)
    with pytest.raises(AttenuationDenied):
        attenuate(root, max_artifacts=2)
    with pytest.raises(AttenuationDenied):
        attenuate(root, max_diff_lines=20)
    with pytest.raises(AttenuationDenied):
        attenuate(root, expires_at_ms=2000)
    with pytest.raises(AttenuationDenied):
        attenuate(root, scopes=("skill", "adapter"))


def test_attenuation_must_narrow_at_least_one_dimension():
    root = root_capability(scopes=("skill",), max_artifacts=1, max_diff_lines=10, expires_at_ms=1000)
    with pytest.raises(AttenuationDenied):
        attenuate(root)


def test_attenuation_cannot_remove_parent_caveats_or_raise_tier():
    root = root_capability(
        scopes=("skill",),
        max_artifacts=2,
        max_diff_lines=10,
        expires_at_ms=1000,
        required_checks=("replay",),
        tier="T0",
    )
    # adding a check is narrowing; removing one would widen
    with pytest.raises(AttenuationDenied):
        attenuate(root, max_artifacts=1, tier="T1")
    child = attenuate(root, max_artifacts=1, add_checks=("diversity",))
    assert verify_chain([root, child])


def test_verify_chain_detects_tampered_child_digest():
    root = root_capability(scopes=("skill",), max_artifacts=2, max_diff_lines=10, expires_at_ms=1000)
    child = attenuate(root, max_artifacts=1)
    from dataclasses import replace

    tampered = replace(child, parent_digest="0" * 64)
    assert not verify_chain([root, tampered])


def test_manager_attenuate_creates_narrower_lease():
    clock = FakeClock()
    manager = UpdateLeaseManager(clock)
    parent = manager.request(
        lease_id="ul-1",
        agent_id="agent-1",
        scope="skill",
        candidate_ref="s@1",
        max_change={"max_artifacts": 2, "max_diff_lines": 100},
        rollback_point="s@0",
        approver="human:boss",
        tier="T1",
        ttl_ms=10_000,
    )
    child = manager.attenuate("ul-1", child_lease_id="ul-1-child", max_artifacts=1, ttl_ms=5_000)
    assert child.max_change["max_artifacts"] == 1
    assert child.expires_at_ms <= parent.expires_at_ms
    manager.validate_for_use(
        "ul-1-child", agent_id="agent-1", scope="skill", candidate_ref="s@1", change={"artifacts": 1, "diff_lines": 5}
    )
    with pytest.raises(LeaseDenied):
        manager.validate_for_use(
            "ul-1-child",
            agent_id="agent-1",
            scope="skill",
            candidate_ref="s@1",
            change={"artifacts": 2, "diff_lines": 5},
        )


def test_manager_attenuate_rejects_widening_and_bad_status():
    clock = FakeClock()
    manager = UpdateLeaseManager(clock)
    manager.request(
        lease_id="ul-1",
        agent_id="agent-1",
        scope="skill",
        candidate_ref="s@1",
        max_change={"max_artifacts": 1, "max_diff_lines": 10},
        rollback_point="s@0",
        approver="human:boss",
        tier="T1",
        ttl_ms=10_000,
    )
    with pytest.raises(AttenuationDenied):
        manager.attenuate("ul-1", child_lease_id="ul-2", max_artifacts=5)
    with pytest.raises(AttenuationDenied):
        manager.attenuate("ul-1", child_lease_id="ul-3", scope="adapter")
    with pytest.raises(AttenuationDenied):
        manager.attenuate("ul-1", child_lease_id="ul-4", max_artifacts=0, candidate_ref="other@2")
    manager.settle("ul-1", "applied")
    with pytest.raises(AttenuationDenied):
        manager.attenuate("ul-1", child_lease_id="ul-5", max_artifacts=1)

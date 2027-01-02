import pytest

from agh_cgk.adapters.onboarding import ROOT, SECTIONS, deliver_private_guide, validate_release


def test_first_real_private_guide_and_restarts(tmp_path):
    seen = []

    def send(n):
        seen.append(n)
        return True

    d = tmp_path / "notices"
    assert deliver_private_guide(d, send, connected=False, private=True)["status"] == "disabled"
    assert deliver_private_guide(d, send, connected=True, private=False)["status"] == "disabled"
    assert not d.exists()
    r = deliver_private_guide(d, send, connected=True, private=True)
    assert r["status"] == "welcome" and r["delivered"]
    assert seen[0]["sections"] == SECTIONS
    assert deliver_private_guide(d, send, connected=True, private=True)["status"] == "unchanged"
    assert len(seen) == 1
    assert {p.name for p in d.iterdir()} == {"cgk-onboarding.sqlite"}


def test_delta_only_changed_added_removed_and_rollback(tmp_path):
    seen = []

    def send(n):
        seen.append(n)
        return True

    d = tmp_path / "notice"
    kwargs = {"connected": True, "private": True}
    deliver_private_guide(d, send, installed="1.3.0", sections={"a": "old", "b": "same", "gone": "gone"}, **kwargs)
    deliver_private_guide(d, send, installed="1.4.0", sections={"a": "new", "b": "same", "extra": "added"}, **kwargs)
    assert seen[-1]["kind"] == "incremental"
    assert seen[-1]["sections"] == {"a": "new", "extra": "added"} and seen[-1]["removed"] == ["gone"]
    assert (
        deliver_private_guide(d, send, installed="1.3.0", sections={"a": "old"}, **kwargs)["status"] == "older_runtime"
    )
    assert len(seen) == 2


def test_delivery_failure_stays_pending_with_stable_identity(tmp_path):
    seen = []

    def reject(n):
        seen.append(n)
        return False

    def accept(n):
        seen.append(n)
        return True

    kwargs = {"connected": True, "private": True}
    assert deliver_private_guide(tmp_path, reject, **kwargs)["status"] == "delivery_unconfirmed"
    assert deliver_private_guide(tmp_path, accept, **kwargs)["status"] == "welcome"
    assert seen[0]["notice_id"] == seen[1]["notice_id"]


def test_update_check_opt_in_rate_limit_and_check_only(tmp_path):
    seen, requests = [], []

    def send(n):
        seen.append(n)
        return True

    def fetch():
        requests.append(1)
        return {"version": "1.4.0", "url": f"{ROOT}/releases/tag/v1.4.0"}

    kwargs = {"connected": True, "private": True, "installed": "1.3.0", "fetch": fetch}
    deliver_private_guide(tmp_path, send, **kwargs)
    assert requests == []
    deliver_private_guide(tmp_path, send, check_updates=True, now=lambda: 100000, **kwargs)
    assert seen[-1]["sections"] == {} and seen[-1]["available_update"]["version"] == "1.4.0"
    assert not seen[-1]["auto_install"]
    deliver_private_guide(tmp_path, send, check_updates=True, now=lambda: 100001, **kwargs)
    assert len(requests) == 1
    deliver_private_guide(tmp_path, send, check_updates=True, now=lambda: 200000, **kwargs)
    assert len(requests) == 2 and len(seen) == 2


def test_network_failure_does_not_block_local_guide(tmp_path):
    def fail():
        raise OSError("offline")

    r = deliver_private_guide(
        tmp_path, lambda _: True, connected=True, private=True, check_updates=True, fetch=fail, now=lambda: 100000
    )
    assert r["delivered"] and r["update_check_failed"]


@pytest.mark.parametrize(
    "bad",
    [
        {
            "tag_name": "v1.4.0-alpha",
            "draft": False,
            "prerelease": True,
            "html_url": f"{ROOT}/releases/tag/v1.4.0-alpha",
        },
        {"tag_name": "v1.4.0", "draft": True, "prerelease": False, "html_url": f"{ROOT}/releases/tag/v1.4.0"},
        {"tag_name": "v1.4.0", "draft": False, "prerelease": False, "html_url": "https://example.com/evil"},
    ],
)
def test_release_validation_rejects_untrusted_or_prerelease(bad):
    with pytest.raises(ValueError):
        validate_release(bad)


def test_release_only_formal_identity_not_remote_text():
    data = {
        "tag_name": "v1.4.0",
        "draft": False,
        "prerelease": False,
        "html_url": f"{ROOT}/releases/tag/v1.4.0",
        "body": "untrusted",
    }
    assert validate_release(data) == {"version": "1.4.0", "url": data["html_url"]}


def test_symlink_directory_rejected(tmp_path):
    d = tmp_path / "redirect"
    try:
        d.symlink_to(tmp_path, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("directory symlink unavailable on this host")
    with pytest.raises(ValueError):
        deliver_private_guide(d, lambda _: True, connected=True, private=True)


def test_preview_install_receipt_and_only_formal_upgrade(tmp_path):
    from agh_cgk.retrieval.real_sources.release_metadata import _canonical_installed, _installed_version

    assert _installed_version("1.4.0") < _installed_version("2.0.0a1")
    assert _installed_version("v2.0.0-alpha.1") == _installed_version("2.0.0a1")
    assert (
        _installed_version("2.0.0a1")
        < _installed_version("2.0.0b1")
        < _installed_version("2.0.0rc1")
        < _installed_version("2.0.0")
    )
    assert _canonical_installed("v2.0.0-alpha.1") == "2.0.0a1"
    with pytest.raises(ValueError):
        _installed_version("2.0.0-alpha")
    seen = []

    def send(n):
        seen.append(n)
        return True

    kwargs = {"connected": True, "private": True, "installed": "2.0.0a1", "check_updates": True}
    result = deliver_private_guide(
        tmp_path,
        send,
        **kwargs,
        now=lambda: 100000,
        fetch=lambda: {"version": "1.4.0", "url": f"{ROOT}/releases/tag/v1.4.0"},
    )
    assert result["delivered"] and seen[-1]["installed"] == "2.0.0a1"
    assert seen[-1]["available_update"] is None
    result = deliver_private_guide(
        tmp_path,
        send,
        **kwargs,
        now=lambda: 200000,
        fetch=lambda: {"version": "2.0.0-alpha.2", "url": f"{ROOT}/releases/tag/v2.0.0-alpha.2"},
    )
    assert result["update_check_failed"] and not result["delivered"]
    result = deliver_private_guide(
        tmp_path,
        send,
        **kwargs,
        now=lambda: 300000,
        fetch=lambda: {"version": "2.0.0", "url": f"{ROOT}/releases/tag/v2.0.0"},
    )
    assert result["delivered"] and seen[-1]["available_update"]["version"] == "2.0.0"
    assert seen[-1]["auto_install"] is False
    assert (
        deliver_private_guide(tmp_path, send, connected=True, private=True, installed="1.4.0")["status"]
        == "older_runtime"
    )
    with pytest.raises(ValueError):
        validate_release(
            {
                "tag_name": "v2.0.0-alpha.1",
                "draft": False,
                "prerelease": False,
                "html_url": f"{ROOT}/releases/tag/v2.0.0-alpha.1",
            }
        )

"""Installed Windows x64 optional native verification, synthetic local data only."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata as im
import importlib.util
import json
import platform
import shutil
import struct
import sys
from dataclasses import asdict
from pathlib import Path
from zipfile import ZipFile

import agh

import agh_cgk
from agh_cgk.adapters.llm import RuleLLM
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.native_memory import MemoryBackendStatus, NativeMemoryBackend
from agh_cgk.user_relation.native_quality import NativeQualityBackend, QualityBackendStatus
from agh_cgk.user_relation.notebook import LocalNotebook


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root: Path) -> dict[str, str]:
    return {name: sha(root / name) for name in ("original.db", "original.json")}


def identity(wheels: Path) -> dict:
    prefix = Path(sys.prefix).resolve()
    assert sys.version_info[:2] == (3, 12)
    assert sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64")
    assert struct.calcsize("P") == 8
    assert all(Path(m.__file__).resolve().is_relative_to(prefix) for m in (agh, agh_cgk))
    assert im.version("agh-gestalt") == "5.14.0"
    assert im.version("agh-cgk") == "1.4.0"
    legacy = "36ec0da031c5819fe207cd9bfa8265a99c68868d"
    direct = json.loads(im.distribution("agh-gestalt").read_text("direct_url.json"))
    assert direct["vcs_info"]["commit_id"] == legacy
    requirements = im.requires("agh-cgk")
    assert any(legacy in line for line in requirements)
    assert not any("native" in line for line in requirements)
    wheel = next(wheels.glob("agh_cgk-*.whl"))
    direct_cgk = json.loads(im.distribution("agh-cgk").read_text("direct_url.json"))
    assert direct_cgk["archive_info"]["hashes"]["sha256"] == sha(wheel)
    return {
        "python": sys.version,
        "machine": platform.machine(),
        "agh": im.version("agh-gestalt"),
        "agh_commit": legacy,
        "cgk_wheel_sha256": sha(wheel),
        "cgk": im.version("agh-cgk"),
    }


def native_identity(wheels: Path, kind: str) -> dict:
    name = "_cgk_" + kind + "_native"
    pkg = importlib.import_module(name)
    fn = pkg.counts if kind == "memory" else pkg.measure
    ext = importlib.import_module(fn.__module__)
    path = Path(ext.__file__).resolve()
    assert path.is_relative_to(Path(sys.prefix).resolve()) and path.suffix.lower() == ".pyd"
    data = path.read_bytes()
    assert data[:2] == b"MZ"
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    assert data[pe : pe + 4] == b"PE\0\0" and struct.unpack_from("<H", data, pe + 4)[0] == 0x8664
    wheel = next(wheels.glob(f"*{kind}_native*cp311-abi3-win_amd64.whl"))
    with ZipFile(wheel) as archive:
        assert archive.testzip() is None
        (member,) = [n for n in archive.namelist() if n.endswith(".pyd")]
        assert hashlib.sha256(archive.read(member)).hexdigest() == sha(path)
    assert pkg.SCHEMA_VERSION == 1
    return {"module_sha256": sha(path), "wheel_sha256": sha(wheel), "machine": "PE32+ x64"}


def layer(db: Path, *, opted: bool) -> RelationLayer:
    model = RuleLLM({"构建": "构建在空输入时解析失败，函数返回了 None。"})
    ctx = CGKContext(clock=FakeClock(), llm=model)
    return RelationLayer(
        ctx,
        notebook=LocalNotebook(db, lexical_backend=NativeMemoryBackend() if opted else None),
        lexical_quality_backend=NativeQualityBackend() if opted else None,
    )


def exercise(db: Path, profile: Path, *, opted: bool, available: bool) -> tuple[dict, RelationLayer]:
    r = layer(db, opted=opted)
    assert r.load_state(profile)["loaded"]
    recalls = []
    for query in ("实验草稿", "绘图报告", "讨论模型设计"):
        reply = r.converse(user_message="回忆:" + query, learn_unknown=False)
        recalls.append(reply["text"])
        status = r.notebook.lexical_backend_status
        assert (
            status == (MemoryBackendStatus.NATIVE if available else MemoryBackendStatus.UNAVAILABLE)
            if opted
            else status is None
        )
    assert "实验草稿讨论模型设计" in recalls[0]
    diagnostics = []
    for query in ("构建为什么在空输入时失败", "构建报错时应该先查什么"):
        reply = r.converse(user_message=query, style="short", learn_unknown=False, retry_repetition=False)
        diagnostics.append({"text": reply["text"], "quality": reply["quality"], "warnings": reply["quality_warnings"]})
        status = r.quality.lexical_backend_status
        assert (
            status == (QualityBackendStatus.NATIVE if available else QualityBackendStatus.UNAVAILABLE)
            if opted
            else status is None
        )
    assert any(d["text"] for d in diagnostics)
    assert r.ctx.store.verify()
    return {"recalls": recalls, "diagnostics": diagnostics}, r


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pure", "native", "uninstalled"))
    parser.add_argument("--receipts", required=True, type=Path)
    parser.add_argument("--wheels", required=True, type=Path)
    args = parser.parse_args()
    root = args.receipts
    native = args.stage == "native"
    for kind in ("memory", "quality"):
        assert (importlib.util.find_spec("_cgk_" + kind + "_native") is not None) == native
    info = identity(args.wheels)
    if args.stage == "pure":
        initial = layer(root / "original.db", opted=False)
        for text in ("实验草稿讨论模型设计", "数据绘图报告样例", "机器学习笔记"):
            assert initial.converse(user_message="记住:" + text, learn_unknown=False)["note_status"] == "saved"
        initial.persist_state(root / "original.json")
        original = snapshot(root)
        baseline, _ = exercise(root / "original.db", root / "original.json", opted=False, available=False)
        fallback, _ = exercise(root / "original.db", root / "original.json", opted=True, available=False)
        assert baseline == fallback
        assert snapshot(root) == original
        info.update(original=original, results=baseline, absent_fallback=True)
    else:
        seed = json.loads((root / "pure.json").read_text(encoding="utf-8"))
        assert snapshot(root) == seed["original"]
        db, profile = root / f"{args.stage}.db", root / f"{args.stage}-state.json"
        shutil.copyfile(root / "original.db", db)
        shutil.copyfile(root / "original.json", profile)
        results, r = exercise(db, profile, opted=True, available=native)
        assert results == seed["results"]
        # Exercise actual non-exact pair overlap rather than merely importing a module.
        if native:
            mem = NativeMemoryBackend().measure("模型设计", ["模型迭代设计", "不相关"])
            quality = NativeQualityBackend().measure("构建失败", "构建失败", ["构建失败"])
            assert mem.status is MemoryBackendStatus.NATIVE
            assert mem.denominator_pairs > 0 and any(x is not None and x > 0 for x in mem.counts)
            assert quality.status is QualityBackendStatus.NATIVE and any(x > 0 for x in quality.metrics)
            info.update(
                memory_probe=asdict(mem),
                quality_probe=asdict(quality),
                memory_extension=native_identity(args.wheels, "memory"),
                quality_extension=native_identity(args.wheels, "quality"),
            )
        assert r.converse(user_message="忘掉:数据绘图", learn_unknown=False)["note_status"] == "deleted"
        r.persist_state(profile)
        assert sha(db) != seed["original"]["original.db"]
        assert snapshot(root) == seed["original"]
        info.update(original=seed["original"], results=results, original_unchanged=True)
    (root / f"{args.stage}.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

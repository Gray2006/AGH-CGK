"""Explicit CI probe: real public official release metadata + isolated Git tag transfer."""

import json
import subprocess
import sys
from pathlib import Path

from agh_cgk.retrieval.real_sources.release_metadata import official_latest
from agh_cgk.retrieval.real_sources.source_checkout import prepare_source_update

source, staged, receipt = [Path(p).resolve() for p in sys.argv[1:]]
target = official_latest()
head = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
assert head == "b77ac1e1d84e22c56a1156c43726e3ba3fc00157"
marker = source / "private-update-test-marker.txt"
marker.write_text("never copied", encoding="utf-8")
out = prepare_source_update(source, staged, approved_version=target["version"], installed="1.2.0")
assert out["status"] == "prepared" and not out["installed"] and not out["original_changed"]
assert marker.read_text(encoding="utf-8") == "never copied" and not (staged / marker.name).exists()
assert subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip() == head
out.pop("destination")
out["release_url"] = target["url"]
receipt.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
print(json.dumps(out))

import json
import subprocess
import sys


def test_fresh_process_agh_on_demand(tmp_path):
    code = """
import json,sys
from pathlib import Path
from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.lexicon import Sense
from agh_cgk.runtime.capacity import Capacity
assert "agh" not in sys.modules
k=CognitiveKernel(Path(sys.argv[1]),principal="alice",scope="private",
total_tokens=1000,foreground_tokens=200,slots=2,capacity=Capacity(memory_bytes=100),
protected=Capacity(),module_demands={n:Capacity(memory_bytes=10)
for n in ("lexicon","affect","world","planner","experience","training")})
assert "agh" not in sys.modules and not k.status()["modules"]
k.record_word(Sense("one","private","alice","词","m","含义",("c",),"s",1,1,True),authorized=True)
a=k.word("词",("c",),effective_ms=2,known_ms=2,authorized=True)
assert a.meaning=="含义" and "agh" not in sys.modules
from agh_cgk.cognitive.host_word import lookup as word_lookup
from agh_cgk.cognitive.host_context import lookup as context_lookup
assert "agh" not in sys.modules
from agh_cgk.cognitive.kernel import decide
from agh_cgk.cognitive.decision import decide as original
assert decide is original and "agh" in sys.modules
from agh_cgk.cognitive.kernel import TrainingArchive
from agh_cgk.cognitive.training_archive import TrainingArchive as OriginalArchive
assert TrainingArchive is OriginalArchive
print(json.dumps({"lexical":a.meaning,"after_decision":True}))
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path / "kernel")],
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    assert json.loads(result.stdout) == {"lexical": "含义", "after_decision": True}

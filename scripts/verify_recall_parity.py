"""Verify bounded Python/TypeScript-host recall parsing against identical input."""

import json
import subprocess
from pathlib import Path

from agh_cgk.cognitive.recall import explicit_recall_query


def main():
    terms = {"纸鹤": ("学习", "游戏"), "灯塔": ("写稿",), "学习": ("学习",)}
    texts = []
    for term in terms:
        for left, right in (("“", "”"), ("「", "」"), ('"', '"'), ("'", "'")):
            q = left + term + right
            for before in ("学习时", "写稿的时候", "", "不是学习时", "翻译：", "别查"):
                for tail in ("是什么意思？", "还记得吗？", "很漂亮。"):
                    texts.append(before + q + tail)
    texts.extend(("“纸鹤”和“灯塔”都是什么意思？", "你还记得“未授权”吗？", "不要查“纸鹤”的含义", "学习" + "x" * 2001))
    expected = []
    for text in texts:
        row = explicit_recall_query(
            text, terms, scope="private", speaker="fixture", effective_ms=2, known_ms=2, authorized=True
        )
        expected.append(None if row is None else {"term": row.term, "contexts": list(row.contexts)})
    plugin = (Path(__file__).resolve().parents[1] / "integrations/dsh/next-word.js").as_uri()
    source = f"""import {{uniqueDirectRecall}} from {json.dumps(plugin)};
import {{readFileSync}} from 'node:fs';
const run=JSON.parse(readFileSync(0,'utf8'));
const terms=new Map(Object.entries(run.terms));
console.log(JSON.stringify(run.texts.map(text=>uniqueDirectRecall(text,terms))));
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", source],
        input=json.dumps({"terms": terms, "texts": texts}, ensure_ascii=False),
        encoding="utf-8",
        capture_output=True,
        check=True,
        timeout=30,
    )
    actual = json.loads(result.stdout)
    assert actual == expected
    print(f"{len(texts)} exact Python/DSH parser agreement; narrow scope only, not natural-language quality.")


if __name__ == "__main__":
    main()

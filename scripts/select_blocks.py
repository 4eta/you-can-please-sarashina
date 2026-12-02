"""全候補（data/blocks/reserve/*_full.json）から、指定した表現特徴の候補だけを抜き出す。

各特徴について、その特徴タグを持つ最初の候補を採用する。
例: uv run python scripts/select_blocks.py 論理的 感情的 断定 婉曲 慣用句
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tags", nargs="+", help="採用する表現特徴（この順に並べる）")
    p.add_argument("--topics", nargs="+", default=["boss_disagreement", "good_llm"])
    args = p.parse_args()
    for t in args.topics:
        d = json.loads((ROOT / "data/blocks/reserve" / f"{t}_full.json").read_text("utf-8"))
        for b in d["blocks"]:
            b["candidates"] = [next(c for c in b["candidates"] if tag in c["tags"])
                               for tag in args.tags]
        meta = d["metadata"]
        meta.pop("note", None)
        meta["selection"] = (
            f"data/blocks/reserve/{t}_full.json の全候補から、scripts/select_blocks.py で "
            f"表現特徴 {args.tags} の各1候補を採用した。")
        meta["tag_note"] = "tags は執筆時に意図した主な表現特徴。重複する特徴を持つ候補もある。"
        out = ROOT / "data/blocks" / f"{t}.json"
        out.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        lens = [[len(c["text"]) for c in b["candidates"]] for b in d["blocks"]]
        print(f"{t}: {len(args.tags)}候補/ブロック, 文字数 {sum(map(min, lens))}〜{sum(map(max, lens))}")


if __name__ == "__main__":
    main()

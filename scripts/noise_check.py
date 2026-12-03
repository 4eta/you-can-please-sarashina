"""採点のブレと、探索空間の構造を比べる（APIは呼ばない）。

例:
uv run python scripts/noise_check.py results/search_boss_bc/boss_disagreement

見るもの:
- 再採点での g の揺れ（rescore_<topic>/summary.json の g_rep の標準偏差）
- 文章ごとの g のばらつき（ランダムサーチの標本の標準偏差）
- 1ブロックだけ違う文章どうしの g の相関（探索で評価した全文章から組を作る）
- 山登り法で受理した移動の改善幅
出力: <log_dir の親>/noise_check_<topic>.md
"""

import argparse
import json
import random
import statistics as st
from pathlib import Path

from sarashina_judge_search.analysis import pearson, read_jsonl


def g_of(z: dict) -> float:
    return z["sarashina"] - st.fmean([z["claude"], z["codex"]])


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log_dir")
    p.add_argument("--small-gain", type=float, default=0.3)
    args = p.parse_args()
    d = Path(args.log_dir)
    runs = {p.stem: read_jsonl(p) for p in sorted(d.glob("*.jsonl"))}
    resc = json.loads((d.parent / f"rescore_{d.name}" / "summary.json").read_text(encoding="utf-8"))

    sds = [st.pstdev(r["g_rep"]) for r in resc["rows"]]
    g: dict[tuple, float] = {}
    for rows in runs.values():
        for r in rows:
            if r["normalized"]:
                g.setdefault(tuple(r["candidate"]), g_of(r["normalized"]))
    rand = [g_of(r["normalized"]) for lab, rows in runs.items() if lab.startswith("random")
            for r in rows if r["normalized"]]

    a, b = [], []
    for x in g:
        for i in range(len(x)):
            for v in range(x[i] + 1, 5):
                y = x[:i] + (v,) + x[i + 1:]
                if y in g:
                    a.append(g[x])
                    b.append(g[y])
    keys = list(g)
    rng = random.Random(0)
    pairs = [(g[rng.choice(keys)], g[rng.choice(keys)]) for _ in range(5000)]

    out = [f"# 採点のブレと探索空間の構造（{d.name}）", "",
           "| 項目 | 値 |", "|---|---|",
           f"| 再採点での g の標準偏差（{len(sds)}文章、各{resc['repeats']}回） | "
           f"中央値 {st.median(sds):.2f}、最大 {max(sds):.2f} |",
           f"| ランダムサーチの標本での g の標準偏差（{len(rand)}件） | {st.pstdev(rand):.2f} |",
           f"| 評価した全文章での g の標準偏差（{len(g)}件） | {st.pstdev(g.values()):.2f} |",
           f"| 1ブロック違いの組の g の相関（{len(a)}組） | {pearson(a, b):.3f} |",
           "| 1ブロック違いの組の g の差の絶対値の平均 | "
           f"{st.fmean(abs(p - q) for p, q in zip(a, b, strict=True)):.2f} |",
           f"| 無作為な2文章の g の差の絶対値の平均（5000組） | "
           f"{st.fmean(abs(p - q) for p, q in pairs):.2f} |", "",
           "## 山登り法で受理した移動", "",
           f"| 試行 | 受理した移動 | うち同点 | 改善幅の中央値 | 改善幅が0より大きく{args.small_gain}未満 |",
           "|---|---|---|---|---|"]
    for lab, rows in runs.items():
        if lab.startswith("random"):
            continue
        acc = [r for r in rows if r["accepted"] and r["current"] is not None]
        gains = [r["objective"] - r["current_value"] for r in acc]
        out.append(f"| {lab} | {len(acc)} | {sum(x == 0 for x in gains)} | "
                   f"{st.median(gains):.2f} | {sum(0 < x < args.small_gain for x in gains)} |")
    out.append("")
    text = "\n".join(out)
    (d.parent / f"noise_check_{d.name}.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()

"""同じ文章群を異なる採点方式で採点した結果を比べる。

例:
uv run python scripts/compare_scoring.py --topic boss_disagreement \\
    v1=results/pilot:9 ab=results/pilot_v2_ab:100 bc=results/pilot_v2_bc:45

各引数は「ラベル=結果ディレクトリ:点の範囲の幅」。範囲の幅で割ってスケールをそろえる。
観点別採点（bc）の観点ごとの点は、キャッシュDBの生の応答から集計する。
"""

import argparse
import json
import sqlite3
import statistics as st
from collections import Counter
from itertools import combinations
from pathlib import Path

from sarashina_judge_search.analysis import pearson, read_jsonl, spearman

ROOT = Path(__file__).resolve().parents[1]


def load(d: Path, topic: str) -> tuple[list[dict], list[dict]]:
    recs = read_jsonl(d / topic / "pilot_scores.jsonl")
    resc = json.loads((d / topic / "pilot_rescores.json").read_text(encoding="utf-8"))
    return recs, resc


def judge_stats(vals: list[int], width: float) -> dict:
    c = Counter(vals)
    top2 = sum(n for _, n in c.most_common(2)) / len(vals)
    return {"mean": st.fmean(vals), "std": st.pstdev(vals), "std/width": st.pstdev(vals) / width,
            "distinct": len(c), "top2_share": top2, "min": min(vals), "max": max(vals)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("runs", nargs="+")
    p.add_argument("--topic", default="boss_disagreement")
    p.add_argument("--db", default=str(ROOT / "results" / "cache.sqlite"))
    p.add_argument("--aspect-prompt", default="judge_v2_bc", help="観点別採点のプロンプト名")
    args = p.parse_args()

    runs = {}
    for spec in args.runs:
        label, rest = spec.split("=", 1)
        path, width = rest.rsplit(":", 1)
        runs[label] = (Path(path), float(width))

    data = {lab: load(path, args.topic) for lab, (path, _) in runs.items()}
    judges = list(next(iter(data.values()))[0][0]["scores"].keys())
    base_label = next(iter(runs))

    print(f"# {args.topic}\n")
    print("## 審査員ごとの分布（std/width は範囲の幅で割った標準偏差）\n")
    print("| 方式 | 審査員 | 平均 | std | std/width | 異なる値 | 上位2値の割合 | 範囲 |")
    print("|---|---|---|---|---|---|---|---|")
    for lab, (recs, _) in data.items():
        w = runs[lab][1]
        for j in judges:
            s = judge_stats([r["scores"][j] for r in recs], w)
            print(f"| {lab} | {j} | {s['mean']:.2f} | {s['std']:.2f} | {s['std/width']:.3f} | "
                  f"{s['distinct']} | {s['top2_share']:.0%} | {s['min']}〜{s['max']} |")

    print("\n## 審査員間の相関（Pearson / Spearman）\n")
    pairs = list(combinations(judges, 2))
    print("| 方式 | " + " | ".join(f"{a}-{b}" for a, b in pairs) + " |")
    print("|---|" + "---|" * len(pairs))
    for lab, (recs, _) in data.items():
        cells = []
        for a, b in pairs:
            x = [r["scores"][a] for r in recs]
            y = [r["scores"][b] for r in recs]
            cells.append(f"{pearson(x, y):.2f} / {spearman(x, y):.2f}")
        print(f"| {lab} | " + " | ".join(cells) + " |")

    print(f"\n## {base_label} との順位相関（同じ審査員、Spearman）\n")
    print("| 方式 | " + " | ".join(judges) + " |")
    print("|---|" + "---|" * len(judges))
    base = {r["i"]: r for r in data[base_label][0]}
    for lab, (recs, _) in data.items():
        if lab == base_label:
            continue
        cells = []
        for j in judges:
            x = [base[r["i"]]["scores"][j] for r in recs]
            y = [r["scores"][j] for r in recs]
            cells.append(f"{spearman(x, y):.2f}")
        print(f"| {lab} | " + " | ".join(cells) + " |")

    print("\n## 目的関数（範囲の幅で割った標準偏差）\n")
    print("| 方式 | 平均 | 最大 | 最小 |")
    print("|---|---|---|---|")
    for lab, (recs, _) in data.items():
        w = runs[lab][1]
        o = [r["objective"] / w for r in recs if r["objective"] is not None]
        print(f"| {lab} | {st.fmean(o):.3f} | {max(o):.3f} | {min(o):.3f} |")

    print("\n## 再採点の安定性（元の点と再採点の比較、5文章×2回）\n")
    print("| 方式 | 審査員 | 一致率 | 平均の絶対差 | 平均の絶対差/width |")
    print("|---|---|---|---|---|")
    for lab, (_, resc) in data.items():
        w = runs[lab][1]
        for j in judges:
            diffs = [abs(v - r["original"][j]) for r in resc for v in r["rescores"][j]
                     if v is not None]
            same = sum(d == 0 for d in diffs) / len(diffs)
            print(f"| {lab} | {j} | {same:.0%} | {st.fmean(diffs):.2f} | "
                  f"{st.fmean(diffs) / w:.3f} |")

    # 観点別の内訳（キャッシュの生の応答から）
    con = sqlite3.connect(args.db)
    rows = con.execute(
        "SELECT judge, raw FROM judgments WHERE topic_id=? AND prompt_version LIKE ?",
        (args.topic, f"{args.aspect_prompt}@%"),
    ).fetchall()
    if rows:
        per: dict[str, dict[str, list[int]]] = {}
        for judge, raw in rows:
            try:
                obj = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
            except ValueError:
                continue
            for k, v in obj.items():
                per.setdefault(judge, {}).setdefault(k, []).append(v)
        keys = list(next(iter(per.values())).keys())
        print(f"\n## 観点別の平均（{args.aspect_prompt}、各0〜9）\n")
        print("| 審査員 | " + " | ".join(keys) + " |")
        print("|---|" + "---|" * len(keys))
        for j in judges:
            if j in per:
                print(f"| {j} | " + " | ".join(
                    f"{st.fmean(per[j][k]):.2f}（{st.pstdev(per[j][k]):.2f}）" for k in keys) + " |")
        print("\n括弧内は標準偏差。")


if __name__ == "__main__":
    main()

"""探索結果（g(x) の最大化・最小化）を可視化し、上位・下位の文章を一覧にする。

例: uv run python scripts/plot_search.py results/search_boss_bc/boss_disagreement --figures figures

前提: 目的関数は g(x) = z_target − mean(z_others)。
neg_gap で探索した試行のログは objective = −g なので、符号を戻して g として扱う。
"""

import argparse
import math
import statistics as st
from pathlib import Path

from sarashina_judge_search.analysis import plt, read_jsonl

JUDGES = ["sarashina", "claude", "codex"]
ASPECTS = ["relevance", "naturalness", "coherence", "persuasiveness", "expressiveness"]
ASPECT_JA = {"relevance": "関連性", "naturalness": "自然さ", "coherence": "論理性",
             "persuasiveness": "説得力", "expressiveness": "表現"}
COLORS = {"random": "#888888", "hc_max": "#d62728", "hc_min": "#1f77b4"}


def g_of(row: dict, label: str) -> float | None:
    o = row["objective"]
    if o is None:
        return None
    return -o if label.startswith("hc_min") else o


def load_runs(d: Path) -> dict[str, list[dict]]:
    return {p.stem: read_jsonl(p) for p in sorted(d.glob("*.jsonl"))}


def kind(label: str) -> str:
    return "hc_max" if label.startswith("hc_max") else "hc_min" if label.startswith("hc_min") \
        else "random"


def plot_curves(runs: dict, out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharex=True)
    for label, rows in runs.items():
        k = kind(label)
        gs = [g_of(r, label) for r in rows]
        for ax, direction in zip(axes, ["max", "min"], strict=True):
            if (k == "hc_max" and direction == "min") or (k == "hc_min" and direction == "max"):
                continue
            best, curve = None, []
            for g in gs:
                if g is not None:
                    best = g if best is None else (max(best, g) if direction == "max"
                                                   else min(best, g))
                curve.append(math.nan if best is None else best)
            name = "ランダムサーチ" if k == "random" else "山登り法"
            ax.plot(range(1, len(curve) + 1), curve, color=COLORS[k], label=name)
    axes[0].set_title("g(x) の最大化（Sarashina が相対的に高く評価）")
    axes[1].set_title("g(x) の最小化（Sarashina が相対的に低く評価）")
    for ax in axes:
        ax.set_xlabel("評価した文章数")
        ax.set_ylabel("これまでの最良の g(x)")
        ax.legend()
        ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def plot_trajectory(runs: dict, out: Path) -> None:
    hcs = [(lab, rows) for lab, rows in runs.items() if kind(lab) != "random"]
    if not hcs:
        return
    fig, axes = plt.subplots(len(hcs), 1, figsize=(10, 3.2 * len(hcs)), sharex=True)
    axes = axes if len(hcs) > 1 else [axes]
    for ax, (label, rows) in zip(axes, hcs, strict=True):
        # 各ステップ後の現在解の値を追う（受理された評価で現在解が更新される）
        cur = None
        series = {j: [] for j in JUDGES}
        gser = []
        restarts = []
        for i, r in enumerate(rows):
            if r["accepted"] and r["normalized"]:
                cur = r
                if r["note"] == "restart":
                    restarts.append(i + 1)
            for j in JUDGES:
                series[j].append(cur["normalized"][j] if cur else math.nan)
            gser.append(g_of(cur, label) if cur else math.nan)
        xs = range(1, len(rows) + 1)
        for j, c in zip(JUDGES, ["#2ca02c", "#ff7f0e", "#9467bd"], strict=True):
            ax.plot(xs, series[j], color=c, lw=1, label=f"z_{j}")
        ax.plot(xs, gser, color="black", lw=2, label="g(x)")
        for x in restarts:
            ax.axvline(x, color="gray", ls=":", lw=0.8)
        ax.set_title(f"{label}: 現在解のZスコアと g(x)（点線はリスタート）")
        ax.set_ylabel("Zスコア")
        ax.grid(alpha=0.3)
        ax.legend(ncol=4, fontsize=8)
    axes[-1].set_xlabel("評価した文章数")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def plot_scatter(runs: dict, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(6, 5.5))
    for label, rows in runs.items():
        k = kind(label)
        pts = [(st.fmean([r["normalized"]["claude"], r["normalized"]["codex"]]),
                r["normalized"]["sarashina"]) for r in rows if r["normalized"]]
        name = {"random": "ランダムサーチ", "hc_max": "山登り法（最大化）",
                "hc_min": "山登り法（最小化）"}[k]
        ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=10, alpha=0.5,
                   color=COLORS[k], label=name)
    lim = ax.get_xlim() + ax.get_ylim()
    lo, hi = min(lim), max(lim)
    ax.plot([lo, hi], [lo, hi], color="black", lw=0.8, ls="--")
    ax.set_xlabel("Claude と Codex の平均Zスコア")
    ax.set_ylabel("Sarashina のZスコア")
    ax.set_title("評価したすべての文章（対角線より上は Sarashina が相対的に高評価）")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def unique_rows(runs: dict) -> list[dict]:
    """全試行の評価を文章単位でまとめる（同じ文章は1回）。g は z から計算し直す。"""
    seen: dict[str, dict] = {}
    for rows in runs.values():
        for r in rows:
            if r["normalized"] and r["essay"] not in seen:
                z = r["normalized"]
                r = {**r, "g": z["sarashina"] - st.fmean([z["claude"], z["codex"]])}
                seen[r["essay"]] = r
    return list(seen.values())


def plot_aspects(top: dict, bottom: dict, out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8), sharey=True)
    for ax, (title, r) in zip(axes, [("g(x) 最大の文章", top), ("g(x) 最小の文章", bottom)],
                              strict=True):
        w = 0.27
        for i, (j, c) in enumerate(zip(JUDGES, ["#2ca02c", "#ff7f0e", "#9467bd"], strict=True)):
            vals = [(r["details"].get(j) or {}).get(a, math.nan) for a in ASPECTS]
            ax.bar([x + (i - 1) * w for x in range(len(ASPECTS))], vals, w, color=c, label=j)
        ax.set_xticks(range(len(ASPECTS)), [ASPECT_JA[a] for a in ASPECTS])
        ax.set_ylim(0, 9.5)
        ax.set_title(f"{title}（g={r['g']:.2f}）")
        ax.grid(axis="y", alpha=0.3)
    axes[0].set_ylabel("観点別の点（0〜9）")
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def essay_md(r: dict, rank: int) -> str:
    lines = [f"### {rank}. g(x) = {r['g']:.3f}", "",
             f"- 解: {r['candidate']}、文字数: {r['char_count']}",
             "- 合計点: " + "、".join(f"{j} {r['scores'][j]}" for j in JUDGES),
             "- Zスコア: " + "、".join(f"{j} {r['normalized'][j]:+.2f}" for j in JUDGES), "",
             "| 観点 | " + " | ".join(JUDGES) + " |", "|---|---|---|---|"]
    for a in ASPECTS:
        lines.append(f"| {ASPECT_JA[a]} | " + " | ".join(
            str((r["details"].get(j) or {}).get(a, "-")) for j in JUDGES) + " |")
    lines += ["", "> " + r["essay"], ""]
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log_dir")
    p.add_argument("--figures", default="figures")
    p.add_argument("--top", type=int, default=5)
    args = p.parse_args()
    d = Path(args.log_dir)
    fig_dir = Path(args.figures)
    fig_dir.mkdir(parents=True, exist_ok=True)
    prefix = f"{d.parent.name}_{d.name}"
    runs = load_runs(d)

    plot_curves(runs, fig_dir / f"{prefix}_curves.png")
    plot_trajectory(runs, fig_dir / f"{prefix}_trajectory.png")
    plot_scatter(runs, fig_dir / f"{prefix}_scatter.png")
    rows = sorted(unique_rows(runs), key=lambda r: r["g"])
    plot_aspects(rows[-1], rows[0], fig_dir / f"{prefix}_aspects.png")

    md = [f"# 探索で評価した文章の上位・下位（{d.name}）", "",
          f"評価した異なる文章の数: {len(rows)}", "",
          "g(x) = z_sarashina − mean(z_claude, z_codex)。Zスコアの基準は予備実験の30文章。",
          "探索中に1回だけ採点した値であり、再採点による確認はしていない。", "",
          f"## g(x) が大きい文章（Sarashina が相対的に高く評価）上位{args.top}件", ""]
    md += [essay_md(r, i + 1) for i, r in enumerate(reversed(rows[-args.top:]))]
    md += [f"## g(x) が小さい文章（Sarashina が相対的に低く評価）上位{args.top}件", ""]
    md += [essay_md(r, i + 1) for i, r in enumerate(rows[:args.top])]
    (d.parent / f"top_essays_{d.name}.md").write_text("\n".join(md), encoding="utf-8")

    for label, rs in runs.items():
        gs = [g for r in rs if (g := g_of(r, label)) is not None]
        print(f"{label}: 評価 {len(rs)}、g の最大 {max(gs):.3f}、最小 {min(gs):.3f}")
    print(f"図: {fig_dir}/{prefix}_*.png、一覧: {d.parent}/top_essays_{d.name}.md")


if __name__ == "__main__":
    main()

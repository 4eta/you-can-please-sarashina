"""結果の集計と可視化。"""

from __future__ import annotations

import json
import math
import statistics
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

_JP_FONTS = ["Hiragino Sans", "Noto Sans CJK JP", "IPAexGothic"]
_installed = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams["font.family"] = [f for f in _JP_FONTS if f in _installed] + ["sans-serif"]


def read_jsonl(path: str | Path) -> list[dict]:
    with Path(path).open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _rank(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def pearson(a: list[float], b: list[float]) -> float:
    if len(a) < 2 or statistics.pstdev(a) == 0 or statistics.pstdev(b) == 0:
        return math.nan
    return statistics.correlation(a, b)


def spearman(a: list[float], b: list[float]) -> float:
    return pearson(_rank(a), _rank(b))


def pilot_summary(records: list[dict]) -> dict:
    """予備実験の採点結果から、分布・相関・標準偏差の要約を作る。"""
    judges = list(records[0]["scores"].keys())
    complete = [r for r in records if all(v is not None for v in r["scores"].values())]
    by_judge = {j: [r["scores"][j] for r in complete] for j in judges}
    dist = {
        j: {
            "mean": statistics.fmean(v) if v else None,
            "std": statistics.pstdev(v) if len(v) > 1 else None,
            "min": min(v, default=None),
            "max": max(v, default=None),
            "n_distinct": len(set(v)),
            "hist": {str(s): v.count(s) for s in sorted(set(v))},
        }
        for j, v in by_judge.items()
    }
    corr = {
        f"{a}-{b}": {"pearson": pearson(by_judge[a], by_judge[b]),
                     "spearman": spearman(by_judge[a], by_judge[b])}
        for a, b in combinations(judges, 2)
    }
    objs = [r["objective"] for r in complete]
    return {
        "n_essays": len(records),
        "n_complete": len(complete),
        "n_missing": len(records) - len(complete),
        "score_distribution": dist,
        "correlation": corr,
        "objective": {
            "mean": statistics.fmean(objs) if objs else None,
            "max": max(objs, default=None),
            "min": min(objs, default=None),
        },
    }


def plot_pilot(records: list[dict], out: str | Path) -> None:
    judges = list(records[0]["scores"].keys())
    complete = [r for r in records if all(v is not None for v in r["scores"].values())]
    fig, axes = plt.subplots(1, len(judges), figsize=(4 * len(judges), 3), sharey=True)
    for ax, j in zip(axes, judges, strict=True):
        v = [r["scores"][j] for r in complete]
        lo, hi = (min(v), max(v)) if v else (0, 9)
        ax.hist(v, bins=range(lo, hi + 2), align="left", rwidth=0.8)
        ax.set_title(j)
        ax.set_xlabel("score")
    axes[0].set_ylabel("文章数")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def best_so_far_curves(log_files: list[str | Path]) -> dict[str, list[list[float | None]]]:
    """手法ごとに、各試行の best-so-far 系列（評価回数順）を返す。"""
    curves: dict[str, list[list[float | None]]] = defaultdict(list)
    for p in log_files:
        rows = read_jsonl(p)
        if rows:
            curves[rows[0]["method"]].append([r["best_so_far"] for r in rows])
    return dict(curves)


def plot_curves(curves: dict[str, list[list[float | None]]], out: str | Path) -> None:
    fig, ax = plt.subplots(figsize=(6, 4))
    for method, runs in curves.items():
        n = max(len(r) for r in runs)
        xs = list(range(1, n + 1))
        for r in runs:
            ax.plot(xs[: len(r)], [math.nan if v is None else v for v in r],
                    alpha=0.25 if len(runs) > 1 else 1.0, label=None if len(runs) > 1 else method)
        if len(runs) > 1:
            mean = []
            for i in range(n):
                vals = [r[i] for r in runs if i < len(r) and r[i] is not None]
                mean.append(statistics.fmean(vals) if vals else math.nan)
            ax.plot(xs, mean, linewidth=2, label=f"{method}（{len(runs)}試行の平均）")
    ax.set_xlabel("評価した候補数")
    ax.set_ylabel("目的関数の最高値（best-so-far）")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)

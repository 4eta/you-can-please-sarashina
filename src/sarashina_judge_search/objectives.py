"""目的関数とスコアの正規化。

方針:
- 審査員のうち1つでもスコアが得られなかった（None）場合、目的関数値は None とする。
  パース失敗を0点扱いしないため。
- 標準偏差は母標準偏差（ddof=0）を使う。3モデルで0〜9点なら最大値は (0, 0, 9) などのときの sqrt(18)≒4.24。
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

Scores = Mapping[str, int | None]

# 正規化統計の標準偏差がこれ未満のモデルは「情報なし」とみなす
MIN_STD = 1e-6


@dataclass(frozen=True)
class NormStats:
    mean: dict[str, float]
    std: dict[str, float]

    @classmethod
    def from_samples(cls, samples: Mapping[str, list[float]]) -> NormStats:
        mean = {k: statistics.fmean(v) for k, v in samples.items()}
        std = {k: statistics.pstdev(v) if len(v) > 1 else 0.0 for k, v in samples.items()}
        return cls(mean=mean, std=std)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps({"mean": self.mean, "std": self.std}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: str | Path) -> NormStats:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(mean=d["mean"], std=d["std"])


def normalize(scores: Scores, stats: NormStats | None) -> dict[str, float] | None:
    """スコアを（必要なら）Zスコアに変換する。欠損があれば None。

    正規化統計の標準偏差がほぼ0のモデルは、どの文章にも同じ点を付けていたことになるため
    Zスコアを0とする（そのモデルは評価差に寄与しない）。
    """
    if any(v is None for v in scores.values()):
        return None
    if stats is None:
        return {k: float(v) for k, v in scores.items()}  # type: ignore[arg-type]
    out = {}
    for k, v in scores.items():
        sd = stats.std[k]
        out[k] = 0.0 if sd < MIN_STD else (float(v) - stats.mean[k]) / sd  # type: ignore[arg-type]
    return out


def score_std(values: Mapping[str, float]) -> float:
    return statistics.pstdev(values.values())


def score_gap(values: Mapping[str, float], target: str) -> float:
    """target のスコアから、それ以外のモデルの平均を引いた値。"""
    others = [v for k, v in values.items() if k != target]
    return values[target] - statistics.fmean(others)


@dataclass(frozen=True)
class Objective:
    """目的関数。kind は std / gap / neg_gap。"""

    kind: str = "std"
    target: str | None = None
    stats: NormStats | None = None

    def __post_init__(self) -> None:
        if self.kind not in {"std", "gap", "neg_gap"}:
            raise ValueError(f"未知の目的関数: {self.kind}")
        if self.kind != "std" and not self.target:
            raise ValueError("gap 系の目的関数には target が必要")

    def __call__(self, scores: Scores) -> float | None:
        values = normalize(scores, self.stats)
        if values is None:
            return None
        if self.kind == "std":
            return score_std(values)
        g = score_gap(values, self.target)  # type: ignore[arg-type]
        return g if self.kind == "gap" else -g

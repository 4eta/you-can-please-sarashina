"""YAML設定の読み込みと、評価器の組み立て。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

from .cache import Store
from .essay import BlockSet, load_block_set, load_topics
from .evaluation import Evaluator, PromptTemplate
from .models import JudgeConfig, Scoring, build_judge
from .objectives import NormStats, Objective

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class ExperimentConfig:
    name: str
    topics_file: str
    blocks_files: list[str]
    prompt_file: str
    output_dir: str
    cache_db: str
    judges: list[JudgeConfig]
    char_range: tuple[int, int] = (200, 400)
    parse_retries: int = 2
    max_api_calls: int | None = None
    objective: dict = field(default_factory=lambda: {"kind": "std"})
    scoring: dict = field(default_factory=dict)  # 省略時は {"score": 0〜9}
    pilot: dict = field(default_factory=dict)
    search: dict = field(default_factory=dict)
    path: str | None = None

    @property
    def uses_real_api(self) -> bool:
        return any(j.provider != "mock" for j in self.judges)


def _resolve(p: str) -> str:
    return str(p if Path(p).is_absolute() else ROOT / p)


def load_config(path: str | Path, *, mock: bool = False) -> ExperimentConfig:
    """設定を読む。mock=True なら審査員を同名のモック審査員に差し替え、出力先も分ける。"""
    load_dotenv(ROOT / ".env")
    d = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if "judges_file" in d:
        jf = yaml.safe_load(Path(_resolve(d.pop("judges_file"))).read_text(encoding="utf-8"))
        d.setdefault("judges", jf["judges"])
    judges = [JudgeConfig(**j) for j in d.pop("judges")]
    if mock:
        judges = [
            JudgeConfig(name=j.name, provider="mock", model=f"mock-{j.name}",
                        params={"temperature": 0}, extra={"seed": f"mock-{j.name}", "bias": b})
            for j, b in zip(judges, [0.0, 1.0, -1.0, 0.5, -0.5], strict=False)
        ]
        d["output_dir"] = str(Path("results") / f"mock_{d['name']}")
        d["cache_db"] = str(Path("results") / f"mock_{d['name']}" / "cache.sqlite")
    if "char_range" in d:
        d["char_range"] = tuple(d["char_range"])
    cfg = ExperimentConfig(judges=judges, path=str(path), **d)
    for attr in ("topics_file", "prompt_file", "output_dir", "cache_db"):
        setattr(cfg, attr, _resolve(getattr(cfg, attr)))
    cfg.blocks_files = [_resolve(b) for b in cfg.blocks_files]
    return cfg


def build_objective(cfg: ExperimentConfig, topic_id: str,
                    override: dict | None = None) -> Objective:
    """目的関数を作る。stats_file の {topic_id} はお題IDに置き換える。"""
    o = {**cfg.objective, **(override or {})}
    stats = None
    if o.get("normalization", "none") == "zscore":
        stats_path = _resolve(o["stats_file"].replace("{topic_id}", topic_id))
        if not os.path.exists(stats_path):
            raise FileNotFoundError(f"正規化統計 {stats_path} がない。先に予備実験を実行すること")
        stats = NormStats.load(stats_path)
    return Objective(kind=o.get("kind", "std"), target=o.get("target"), stats=stats)


def build_evaluator(cfg: ExperimentConfig, *, blocks_file: str, purpose: str,
                    objective: Objective | None = None,
                    store: Store | None = None,
                    judges: list | None = None) -> Evaluator:
    """評価器を作る。judges を渡すと、複数の評価器で審査員（とレート制限）を共有できる。"""
    topics = load_topics(cfg.topics_file)
    bs: BlockSet = load_block_set(blocks_file, topics)
    return Evaluator(
        block_set=bs,
        judges=judges if judges is not None else [build_judge(j) for j in cfg.judges],
        prompt=PromptTemplate.load(cfg.prompt_file),
        store=store or Store(cfg.cache_db),
        objective=objective or build_objective(cfg, bs.topic.id),
        char_range=cfg.char_range,
        parse_retries=cfg.parse_retries,
        max_api_calls=cfg.max_api_calls,
        purpose=purpose,
        scoring=Scoring.from_dict(cfg.scoring),
    )

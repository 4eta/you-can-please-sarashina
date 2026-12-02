"""探索の共通処理：ステップごとの記録。

途中再開の方針:
探索アルゴリズムは乱数シードに対して決定的で、採点結果は永続キャッシュに残る。
そのため中断後に同じ設定・シードで再実行すると、評価済みの文章はキャッシュから返り、
中断した地点から先だけ実際にAPIを呼ぶ。ログは毎回作り直す。
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..evaluation import EvalResult, Evaluator


@dataclass
class StepLogger:
    path: Path
    method: str
    seed: int
    evaluator: Evaluator
    best: float | None = None
    best_x: tuple[int, ...] | None = None
    started: float = field(default_factory=time.perf_counter)
    steps: int = 0

    def __post_init__(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._f = self.path.open("w", encoding="utf-8")
        self._lock = threading.Lock()

    def log(
        self,
        *,
        result: EvalResult,
        current: tuple[int, ...] | None,
        current_value: float | None,
        changed_block: int | None,
        accepted: bool,
        note: str | None = None,
    ) -> None:
        with self._lock:
            self._log(result=result, current=current, current_value=current_value,
                      changed_block=changed_block, accepted=accepted, note=note)

    def _log(self, *, result, current, current_value, changed_block, accepted, note) -> None:
        self.steps += 1
        if result.objective is not None and (self.best is None or result.objective > self.best):
            self.best = result.objective
            self.best_x = result.x
        ev = self.evaluator
        rec = {
            "method": self.method,
            "seed": self.seed,
            "step": self.steps,
            "current": list(current) if current is not None else None,
            "current_value": current_value,
            "candidate": list(result.x) if result.x is not None else None,
            "changed_block": changed_block,
            "scores": result.scores,
            "normalized": result.normalized,
            "details": result.details,
            "objective": result.objective,
            "feasible": result.feasible,
            "accepted": accepted,
            "best_so_far": self.best,
            "best_x": list(self.best_x) if self.best_x is not None else None,
            "char_count": result.char_count,
            "step_api_calls": result.api_calls,
            "step_cache_hits": result.cache_hits,
            "evaluations": ev.n_evaluations,
            "api_calls": ev.n_api_calls,
            "cache_hits": ev.n_cache_hits,
            "parse_failures": ev.n_parse_failures,
            "elapsed_sec": round(time.perf_counter() - self.started, 3),
            "note": note,
            "essay": result.essay,
        }
        self._f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self._f.flush()

    def close(self) -> dict:
        self._f.close()
        return {
            "method": self.method,
            "seed": self.seed,
            "best": self.best,
            "best_x": list(self.best_x) if self.best_x is not None else None,
            "elapsed_sec": round(time.perf_counter() - self.started, 3),
            **self.evaluator.counters(),
        }

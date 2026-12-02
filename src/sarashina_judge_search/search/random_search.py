"""ランダムサーチ：各ブロックの候補を一様ランダムに選んだ解を budget 個評価する。"""

from __future__ import annotations

import random

from ..evaluation import Evaluator
from .common import StepLogger


def random_search(evaluator: Evaluator, budget: int, rng: random.Random,
                  logger: StepLogger) -> dict:
    bs = evaluator.block_set
    seen: set[tuple[int, ...]] = set()
    for _ in range(budget):
        x = bs.random_solution(rng)
        # 同じ解の再評価で予算を浪費しないよう、未評価の解を優先する
        for _ in range(100):
            if x not in seen:
                break
            x = bs.random_solution(rng)
        seen.add(x)
        r = evaluator.evaluate(x)
        logger.log(result=r, current=None, current_value=None, changed_block=None,
                   accepted=r.objective is not None)
    return logger.close()

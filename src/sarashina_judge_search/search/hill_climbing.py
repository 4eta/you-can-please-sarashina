"""山登り法。

近傍: ランダムに k 個のブロックを選び、それぞれ現在と異なる候補に置き換える（既定 k=1）。
受理: 候補の目的関数値が現在解以上なら受理する（accept_ties=False なら真に大きい場合のみ）。
リスタート: restart_after 回連続で改善しなければ、ランダムな解からやり直す（None なら無効）。
評価予算: 初期解の評価も含めて budget 回。
"""

from __future__ import annotations

import random

from ..essay import Solution
from ..evaluation import Evaluator
from .common import StepLogger


def neighbor(x: Solution, sizes: tuple[int, ...], rng: random.Random,
             n_blocks: int = 1) -> tuple[Solution, list[int]]:
    movable = [b for b, s in enumerate(sizes) if s > 1]
    blocks = rng.sample(movable, min(n_blocks, len(movable)))
    y = list(x)
    for b in blocks:
        choice = rng.randrange(sizes[b] - 1)
        y[b] = choice if choice < x[b] else choice + 1
    return tuple(y), sorted(blocks)


def hill_climbing(
    evaluator: Evaluator,
    budget: int,
    rng: random.Random,
    logger: StepLogger,
    *,
    n_blocks: int = 1,
    accept_ties: bool = True,
    restart_after: int | None = None,
    init: Solution | None = None,
) -> dict:
    bs = evaluator.block_set
    sizes = bs.sizes
    seen: set[Solution] = set()
    used = 0

    def start(note: str) -> tuple[Solution | None, float | None]:
        nonlocal used
        x0 = init if (init is not None and note == "init") else bs.random_solution(rng)
        r = evaluator.evaluate(x0)
        used += 1
        seen.add(x0)
        logger.log(result=r, current=None, current_value=None, changed_block=None,
                   accepted=r.objective is not None, note=note)
        return (x0, r.objective) if r.objective is not None else (None, None)

    x, fx = start("init")
    stall = 0
    while used < budget:
        if x is None:  # 初期解が評価できなかった場合はランダムに選び直す
            x, fx = start("restart")
            continue
        y, changed = neighbor(x, sizes, rng, n_blocks)
        for _ in range(100):
            if y not in seen:
                break
            y, changed = neighbor(x, sizes, rng, n_blocks)
        seen.add(y)
        r = evaluator.evaluate(y)
        used += 1
        fy = r.objective
        accept = fy is not None and (fy > fx or (accept_ties and fy == fx))
        improved = fy is not None and fy > fx
        logger.log(result=r, current=x, current_value=fx,
                   changed_block=changed[0] if len(changed) == 1 else None,
                   accepted=accept, note=None if len(changed) == 1 else f"blocks={changed}")
        if accept:
            x, fx = y, fy
        stall = 0 if improved else stall + 1
        if restart_after is not None and stall >= restart_after and used < budget:
            x, fx = start("restart")
            stall = 0
    return logger.close()

"""山登り法（first improvement、局所最適でランダムリスタート）。

近傍: 1ブロックを現在と異なる候補に置き換えた解（n_blocks=1 のとき 6×4=24 個）。
手順:
1. 現在解の近傍をランダムな順に1つずつ評価する（重複なし）。
2. 現在解より良ければ、その場で移る（first improvement）。
   同点は、まだ現在解になったことのない解なら受理する（accept_ties=True のとき）。
3. すべての近傍で移れなければ局所最適とみなし、未評価のランダムな解からやり直す。
評価予算: 初期解・リスタート解の評価も含めて budget 回。
この試行内で評価済みの解は、予算を使わずに既知の値で比較する。
"""

from __future__ import annotations

import random

from ..essay import Solution
from ..evaluation import Evaluator
from .common import StepLogger


def neighbor(x: Solution, sizes: tuple[int, ...], rng: random.Random,
             n_blocks: int = 1) -> tuple[Solution, list[int]]:
    """ランダムな近傍を1つ返す（複数ブロック同時変更にも使える）。"""
    movable = [b for b, s in enumerate(sizes) if s > 1]
    blocks = rng.sample(movable, min(n_blocks, len(movable)))
    y = list(x)
    for b in blocks:
        choice = rng.randrange(sizes[b] - 1)
        y[b] = choice if choice < x[b] else choice + 1
    return tuple(y), sorted(blocks)


def all_neighbors(x: Solution, sizes: tuple[int, ...]) -> list[tuple[Solution, int]]:
    """1ブロックだけ変えた近傍をすべて返す。要素は (近傍解, 変更したブロック)。"""
    out = []
    for b, s in enumerate(sizes):
        for v in range(s):
            if v != x[b]:
                y = list(x)
                y[b] = v
                out.append((tuple(y), b))
    return out


def hill_climbing(
    evaluator: Evaluator,
    budget: int,
    rng: random.Random,
    logger: StepLogger,
    *,
    accept_ties: bool = True,
    init: Solution | None = None,
) -> dict:
    bs = evaluator.block_set
    sizes = bs.sizes
    known: dict[Solution, float | None] = {}  # この試行で評価した解とその値
    visited: set[Solution] = set()  # 現在解になったことのある解
    used = 0

    def evaluate(y: Solution, current: Solution | None, fx: float | None,
                 changed: int | None, note: str | None) -> float | None:
        nonlocal used
        r = evaluator.evaluate(y)
        used += 1
        known[y] = r.objective
        accept = (current is None and r.objective is not None) or (
            current is not None and r.objective is not None and fx is not None
            and (r.objective > fx or (accept_ties and r.objective == fx and y not in visited)))
        logger.log(result=r, current=current, current_value=fx, changed_block=changed,
                   accepted=accept, note=note)
        return r.objective

    def random_start(note: str) -> tuple[Solution | None, float | None]:
        if init is not None and note == "init":
            x0 = init
        else:
            x0 = bs.random_solution(rng)
            for _ in range(1000):
                if x0 not in known:
                    break
                x0 = bs.random_solution(rng)
        fx0 = evaluate(x0, None, None, None, note)
        return (x0, fx0) if fx0 is not None else (None, None)

    x, fx = random_start("init")
    restarts = 0
    while used < budget:
        if x is None:
            x, fx = random_start("restart")
            continue
        visited.add(x)
        order = all_neighbors(x, sizes)
        rng.shuffle(order)
        moved = False
        for y, b in order:
            if used >= budget:
                break
            fy = known[y] if y in known else evaluate(y, x, fx, b, None)
            if fy is not None and (fy > fx or (accept_ties and fy == fx and y not in visited)):
                x, fx = y, fy
                moved = True
                break
        if used >= budget:
            break
        if not moved:  # 局所最適
            restarts += 1
            x, fx = random_start("restart")
    s = logger.close()
    s["restarts"] = restarts
    return s


__all__ = ["all_neighbors", "hill_climbing", "neighbor"]

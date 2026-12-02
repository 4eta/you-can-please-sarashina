import random

from conftest import PROMPT, make_judges

from sarashina_judge_search.analysis import read_jsonl, spearman
from sarashina_judge_search.cache import Store
from sarashina_judge_search.evaluation import Evaluator
from sarashina_judge_search.objectives import Objective
from sarashina_judge_search.search import StepLogger, hill_climbing, neighbor, random_search


def test_neighbor_changes_exactly_k_blocks():
    rng = random.Random(0)
    x = (0, 1, 2, 3, 0, 1)
    for k in (1, 2, 3):
        for _ in range(50):
            y, changed = neighbor(x, (4,) * 6, rng, k)
            diff = [i for i in range(6) if x[i] != y[i]]
            assert diff == changed and len(diff) == k
            assert all(0 <= v < 4 for v in y)


def _ev(tmp_path, bs, db="c.sqlite"):
    return Evaluator(block_set=bs, judges=make_judges(), prompt=PROMPT,
                     store=Store(tmp_path / db), objective=Objective("std"))


def test_random_search_respects_budget(tmp_path, block_set):
    ev = _ev(tmp_path, block_set)
    s = random_search(ev, 20, random.Random(1), StepLogger(tmp_path / "r.jsonl", "random", 1, ev))
    rows = read_jsonl(tmp_path / "r.jsonl")
    assert len(rows) == 20 and s["evaluations"] == 20
    best = [r["best_so_far"] for r in rows]
    assert best == sorted(best)  # best-so-far は単調非減少
    assert s["best"] == max(r["objective"] for r in rows)


def test_hill_climbing_current_value_never_decreases(tmp_path, block_set):
    ev = _ev(tmp_path, block_set)
    s = hill_climbing(ev, 30, random.Random(2),
                      StepLogger(tmp_path / "h.jsonl", "hill_climbing", 2, ev))
    rows = read_jsonl(tmp_path / "h.jsonl")
    assert len(rows) == 30 and s["evaluations"] == 30
    cur = [r["current_value"] for r in rows[1:]]
    assert cur == sorted(cur)
    for r in rows[1:]:
        diff = sum(a != b for a, b in zip(r["current"], r["candidate"], strict=True))
        assert diff == 1 and r["changed_block"] is not None


def test_hill_climbing_restart(tmp_path, block_set):
    ev = _ev(tmp_path, block_set)
    hill_climbing(ev, 40, random.Random(3), StepLogger(tmp_path / "h.jsonl", "hc", 3, ev),
                  restart_after=3, accept_ties=False)
    rows = read_jsonl(tmp_path / "h.jsonl")
    assert len(rows) == 40
    assert any(r["note"] == "restart" for r in rows)


def test_resume_replays_from_cache(tmp_path, block_set):
    """同じシードで再実行すると、同じ軌跡をキャッシュだけで再現する（途中再開の仕組み）。"""
    ev1 = _ev(tmp_path, block_set)
    s1 = hill_climbing(ev1, 25, random.Random(5), StepLogger(tmp_path / "a.jsonl", "hc", 5, ev1))
    ev2 = _ev(tmp_path, block_set)
    s2 = hill_climbing(ev2, 25, random.Random(5), StepLogger(tmp_path / "b.jsonl", "hc", 5, ev2))
    assert s1["best_x"] == s2["best_x"] and s1["best"] == s2["best"]
    assert ev2.n_api_calls == 0 and ev2.n_cache_hits == 75


def test_spearman():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == 1.0
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == -1.0

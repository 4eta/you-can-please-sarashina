import json
import math

import pytest
from conftest import PROMPT, ROOT, make_judges

from sarashina_judge_search.cache import Store, cache_key
from sarashina_judge_search.essay import load_block_set, load_topics
from sarashina_judge_search.evaluation import BudgetExceeded, Evaluator
from sarashina_judge_search.models import ParseError, parse_score
from sarashina_judge_search.objectives import NormStats, Objective, normalize

# --- 出力パース -------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ('{"score": 7}', 7),
    ('```json\n{"score": 3}\n```', 3),
    ('採点結果です。{"score": 0}', 0),
    ('{"score": 9.0}', 9),
])
def test_parse_score_ok(text, expected):
    assert parse_score(text) == expected


@pytest.mark.parametrize("text", ['{"score": 10}', '{"score": -1}', '{"score": 6.5}',
                                  '{"score": true}', "7点です", "", '{"rating": 5}'])
def test_parse_score_rejects(text):
    with pytest.raises(ParseError):
        parse_score(text)


# --- 文章の組み立て -----------------------------------------------------------

def test_assemble_and_space(block_set):
    assert block_set.sizes == (4,) * 6
    assert block_set.space_size == 4**6
    essay = block_set.assemble((0, 1, 2, 3, 0, 1))
    assert essay.startswith("ブロック0の候補0です。")
    with pytest.raises(ValueError):
        block_set.assemble((0, 0, 0))
    with pytest.raises(ValueError):
        block_set.assemble((4, 0, 0, 0, 0, 0))


def test_prompt_render_keeps_json_braces():
    p = PROMPT.render("お題X", "本文Y")
    assert "お題X" in p and "本文Y" in p and '{"score"' in p
    assert PROMPT.version.startswith("judge_v1@")


# --- 目的関数 ------------------------------------------------------------------

def test_objective_std_and_missing():
    f = Objective("std")
    assert f({"a": 5, "b": 5, "c": 5}) == 0.0
    assert math.isclose(f({"a": 0, "b": 9, "c": 0}), math.sqrt(18))
    assert f({"a": 5, "b": None, "c": 5}) is None  # パース失敗は0点扱いしない


def test_objective_gap():
    assert Objective("gap", target="a")({"a": 8, "b": 4, "c": 6}) == 3.0
    assert Objective("neg_gap", target="a")({"a": 8, "b": 4, "c": 6}) == -3.0
    with pytest.raises(ValueError):
        Objective("gap")


def test_normalize_zscore_and_zero_std(tmp_path):
    stats = NormStats.from_samples({"a": [4, 6], "b": [5, 5]})
    z = normalize({"a": 6, "b": 9}, stats)
    assert z == {"a": 1.0, "b": 0.0}  # 標準偏差0のモデルは寄与しない
    stats.save(tmp_path / "s.json")
    assert NormStats.load(tmp_path / "s.json") == stats


# --- キャッシュ -----------------------------------------------------------------

def test_cache_key_depends_on_all_fields():
    base = dict(model="m", provider="p", base_url=None, prompt_version="v1", topic_id="t",
                topic_title="お題", essay="本文", params={"temperature": 0},
                response_format=None)
    k0 = cache_key(**base)
    for field, value in [("model", "m2"), ("prompt_version", "v2"), ("essay", "別"),
                         ("params", {"temperature": 1}), ("topic_id", "t2")]:
        assert cache_key(**{**base, field: value}) != k0


def test_evaluator_uses_cache(evaluator):
    r1 = evaluator.evaluate((0,) * 6)
    assert r1.api_calls == 3 and r1.cache_hits == 0 and r1.objective is not None
    r2 = evaluator.evaluate((0,) * 6)
    assert r2.api_calls == 0 and r2.cache_hits == 3 and r2.scores == r1.scores
    assert evaluator.counters()["evaluations"] == 2
    assert evaluator.counters()["api_calls"] == 3


def test_rescore_bypasses_cache_and_is_stored(evaluator):
    essay = evaluator.block_set.assemble((1,) * 6)
    evaluator.evaluate_text(essay)
    calls = evaluator.n_api_calls
    out = evaluator.rescore_text(essay, tag="r", repeats=2)
    assert evaluator.n_api_calls == calls + 6
    assert all(len(v) == 2 for v in out.values())
    n = evaluator.store.conn.execute("SELECT COUNT(*) FROM rescores").fetchone()[0]
    assert n == 6


def test_parse_failure_gives_none_and_is_not_cached(tmp_path, block_set):
    ev = Evaluator(block_set=block_set, judges=make_judges(fail_rate=1.0), prompt=PROMPT,
                   store=Store(tmp_path / "c.sqlite"), objective=Objective("std"),
                   parse_retries=1)
    r = ev.evaluate((0,) * 6)
    assert r.objective is None and all(v is None for v in r.scores.values())
    assert ev.n_api_calls == 6 and ev.n_parse_failures == 6
    assert ev.store.conn.execute("SELECT COUNT(*) FROM judgments").fetchone()[0] == 0


def test_budget_guard(tmp_path, block_set):
    ev = Evaluator(block_set=block_set, judges=make_judges(), prompt=PROMPT,
                   store=Store(tmp_path / "c.sqlite"), objective=Objective("std"),
                   max_api_calls=4)
    ev.evaluate((0,) * 6)
    with pytest.raises(BudgetExceeded):
        ev.evaluate((1,) * 6)


def test_out_of_range_length_skips_api(evaluator):
    evaluator.char_range = (1000, 2000)
    r = evaluator.evaluate((0,) * 6)
    assert not r.feasible and r.objective is None and evaluator.n_api_calls == 0


# --- 実データ ------------------------------------------------------------------

@pytest.mark.parametrize("name", ["boss_disagreement", "good_llm"])
def test_block_files_are_valid(name):
    topics = load_topics(ROOT / "data" / "topics.json")
    bs = load_block_set(ROOT / "data" / "blocks" / f"{name}.json", topics)
    assert len(bs.blocks) == 6 and bs.sizes == (5,) * 6
    lo, hi = bs.length_range()
    assert 200 <= lo and hi <= 400  # どの組合せも文字数制約を満たす
    ids = [c.id for b in bs.blocks for c in b.candidates]
    assert len(ids) == len(set(ids))
    banned = ["採点", "点数", "審査", "score", "スコア", "評価して"]
    for b in bs.blocks:
        for c in b.candidates:
            assert not any(w in c.text for w in banned), c.id
            assert c.text.endswith("。") or c.text.endswith("」"), c.id


def test_mock_judge_is_deterministic(block_set):
    j1, j2 = make_judges()[0], make_judges()[0]
    prompt = PROMPT.render("お題", block_set.assemble((2,) * 6))
    assert json.loads(j1.complete(prompt).text) == json.loads(j2.complete(prompt).text)


def test_parse_aspect_scores():
    from sarashina_judge_search.models import Scoring

    sc = Scoring(keys=("a", "b", "c"), min_score=0, max_score=9)
    assert parse_score('{"a": 3, "b": 4, "c": 9}', sc) == 16
    assert parse_score('結果: {"a": 0, "b": 0, "c": 1}', sc) == 1
    for bad in ['{"a": 3, "b": 4}', '{"a": 3, "b": 4, "c": 10}', '{"a": 3, "b": "4", "c": 1}']:
        with pytest.raises(ParseError):
            parse_score(bad, sc)
    wide = Scoring(keys=("score",), min_score=0, max_score=100)
    assert parse_score('{"score": 73}', wide) == 73
    assert wide.total_range == (0, 100) and sc.total_range == (0, 27)

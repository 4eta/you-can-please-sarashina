from pathlib import Path

import pytest

from sarashina_judge_search.cache import Store
from sarashina_judge_search.essay import Block, BlockSet, Candidate, Topic
from sarashina_judge_search.evaluation import Evaluator, PromptTemplate
from sarashina_judge_search.models import JudgeConfig, MockJudge
from sarashina_judge_search.objectives import Objective

ROOT = Path(__file__).resolve().parents[1]
PROMPT = PromptTemplate.load(ROOT / "prompts" / "judge_v1.txt")


@pytest.fixture
def block_set() -> BlockSet:
    blocks = [
        Block(name=f"b{b}", candidates=tuple(
            Candidate(id=f"b{b}_{i}", text=f"ブロック{b}の候補{i}です。" + "あ" * 30)
            for i in range(4)))
        for b in range(6)
    ]
    return BlockSet(topic=Topic(id="t", title="テストのお題", claim="主張"), blocks=blocks)


def make_judges(fail_rate: float = 0.0) -> list[MockJudge]:
    return [
        MockJudge(JudgeConfig(name=n, provider="mock", model=f"mock-{n}",
                              extra={"seed": n, "bias": b, "fail_rate": fail_rate}))
        for n, b in [("a", 0.0), ("b", 1.0), ("c", -1.0)]
    ]


@pytest.fixture
def evaluator(tmp_path, block_set) -> Evaluator:
    return Evaluator(block_set=block_set, judges=make_judges(), prompt=PROMPT,
                     store=Store(tmp_path / "cache.sqlite"), objective=Objective("std"))

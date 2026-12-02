"""解ベクトルを文章にして複数の審査員で採点し、目的関数値を返す評価器。

評価回数とAPI呼び出し回数を区別して数える。
- n_evaluations: 探索アルゴリズムが要求した評価の回数。アルゴリズム比較の評価予算はこちら。
- n_api_calls: 実際にAPIを呼んだ回数。キャッシュヒット時は増えない。パース失敗時の再試行は増える。
"""

from __future__ import annotations

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .cache import Store, cache_key
from .essay import BlockSet, Solution
from .models import DEFAULT_SCORING, Judge, ParseError, Scoring, parse_score
from .objectives import Objective, normalize

# 同じ (審査員, 文章) を複数スレッドが同時に採点しないためのキーごとのロック
_KEY_LOCKS: dict[str, threading.Lock] = {}
_KEY_LOCKS_GUARD = threading.Lock()


def _key_lock(key: str) -> threading.Lock:
    with _KEY_LOCKS_GUARD:
        return _KEY_LOCKS.setdefault(key, threading.Lock())


def parse_details(raw: str) -> dict | None:
    """生の応答から採点JSON（観点別の点など）を取り出す。失敗したら None。"""
    try:
        obj = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


class BudgetExceeded(RuntimeError):
    pass


@dataclass(frozen=True)
class PromptTemplate:
    text: str
    version: str

    @classmethod
    def load(cls, path: str | Path) -> PromptTemplate:
        p = Path(path)
        text = p.read_text(encoding="utf-8")
        digest = hashlib.sha256(text.encode()).hexdigest()[:8]
        return cls(text=text, version=f"{p.stem}@{digest}")

    def render(self, topic: str, essay: str) -> str:
        # テンプレートにJSONの波括弧が含まれるため str.format は使わない
        return self.text.replace("{topic}", topic).replace("{essay}", essay)


@dataclass
class EvalResult:
    x: Solution | None
    essay: str
    char_count: int
    scores: dict[str, int | None]
    objective: float | None
    feasible: bool
    api_calls: int = 0
    cache_hits: int = 0
    raw: dict[str, str] = field(default_factory=dict)
    details: dict[str, dict | None] = field(default_factory=dict)  # 観点別の点など
    normalized: dict[str, float] | None = None  # 正規化後のスコア（Zスコアなど）


@dataclass
class Evaluator:
    block_set: BlockSet
    judges: list[Judge]
    prompt: PromptTemplate
    store: Store
    objective: Objective
    char_range: tuple[int, int] = (200, 400)
    parse_retries: int = 2
    max_api_calls: int | None = None
    purpose: str = "search"
    parallel: bool = True  # 審査員を並列に呼ぶ
    scoring: Scoring = DEFAULT_SCORING
    n_evaluations: int = 0
    n_api_calls: int = 0
    n_cache_hits: int = 0
    n_parse_failures: int = 0

    def __post_init__(self) -> None:
        self._lock = threading.Lock()

    def _key(self, judge: Judge, essay: str) -> str:
        c = judge.config
        return cache_key(
            model=c.model,
            provider=c.provider,
            base_url=c.base_url,
            prompt_version=self.prompt.version,
            topic_id=self.block_set.topic.id,
            topic_title=self.block_set.topic.title,
            essay=essay,
            params=c.params,
            response_format=c.response_format,
        )

    def _call(self, judge: Judge, prompt: str) -> tuple[int | None, str, int]:
        """APIを呼び、パースできるまで最大 parse_retries 回まで再試行する。"""
        c = judge.config
        raw = ""
        calls = 0
        for _ in range(self.parse_retries + 1):
            with self._lock:
                if self.max_api_calls is not None and self.n_api_calls >= self.max_api_calls:
                    raise BudgetExceeded(f"API呼び出し上限 {self.max_api_calls} に到達")
                self.n_api_calls += 1
            calls += 1
            try:
                resp = judge.complete(prompt)
            except Exception as e:
                self.store.log_call(judge=c.name, model=c.model, purpose=self.purpose, ok=False,
                                    input_tokens=None, output_tokens=None, cost_usd=None,
                                    error=str(e)[:500])
                raise
            cost = resp.cost_usd
            if cost is None and c.price_per_1m_input is not None and resp.input_tokens is not None:
                cost = resp.input_tokens * c.price_per_1m_input / 1e6
                if c.price_per_1m_output is not None and resp.output_tokens is not None:
                    cost += resp.output_tokens * c.price_per_1m_output / 1e6
            raw = resp.text
            try:
                score = parse_score(resp.text, self.scoring)
            except ParseError as e:
                with self._lock:
                    self.n_parse_failures += 1
                self.store.log_call(judge=c.name, model=c.model, purpose=self.purpose, ok=False,
                                    input_tokens=resp.input_tokens,
                                    output_tokens=resp.output_tokens, cost_usd=cost,
                                    error=f"parse: {e}"[:500])
                continue
            self.store.log_call(judge=c.name, model=c.model, purpose=self.purpose, ok=True,
                                input_tokens=resp.input_tokens, output_tokens=resp.output_tokens,
                                cost_usd=cost)
            return score, raw, calls
        return None, raw, calls

    def judge_text(self, judge: Judge, essay: str) -> tuple[int | None, str, bool]:
        """キャッシュを使って1つの審査員で採点する。戻り値は (score, raw, cache_hit)。

        キャッシュヒット時も、保存してある生の応答を返す。
        """
        key = self._key(judge, essay)
        with _key_lock(key):
            cached = self.store.get_with_raw(key)
            if cached is not None:
                with self._lock:
                    self.n_cache_hits += 1
                return cached[0], cached[1], True
            prompt = self.prompt.render(self.block_set.topic.title, essay)
            score, raw, _ = self._call(judge, prompt)
            if score is not None:
                c = judge.config
                self.store.put(key, judge=c.name, model=c.model,
                               prompt_version=self.prompt.version,
                               topic_id=self.block_set.topic.id, essay=essay, params=c.params,
                               score=score, raw=raw)
            return score, raw, False

    def evaluate_text(self, essay: str, x: Solution | None = None) -> EvalResult:
        with self._lock:
            self.n_evaluations += 1
        n = len(essay)
        lo, hi = self.char_range
        if not lo <= n <= hi:
            names = [j.config.name for j in self.judges]
            return EvalResult(x=x, essay=essay, char_count=n, scores=dict.fromkeys(names),
                              objective=None, feasible=False)
        calls0, hits0 = self.n_api_calls, self.n_cache_hits
        scores: dict[str, int | None] = {}
        raws: dict[str, str] = {}
        if self.parallel and len(self.judges) > 1:
            with ThreadPoolExecutor(max_workers=len(self.judges)) as pool:
                results = list(pool.map(lambda j: self.judge_text(j, essay), self.judges))
        else:
            results = [self.judge_text(j, essay) for j in self.judges]
        details: dict[str, dict | None] = {}
        for j, (s, raw, _) in zip(self.judges, results, strict=True):
            scores[j.config.name] = s
            if raw:
                raws[j.config.name] = raw
                details[j.config.name] = parse_details(raw)
        return EvalResult(
            details=details,
            normalized=normalize(scores, self.objective.stats),
            x=x,
            essay=essay,
            char_count=n,
            scores=scores,
            objective=self.objective(scores),
            feasible=True,
            api_calls=self.n_api_calls - calls0,
            cache_hits=self.n_cache_hits - hits0,
            raw=raws,
        )

    def evaluate(self, x: Solution) -> EvalResult:
        return self.evaluate_text(self.block_set.assemble(x), x=x)

    def rescore_text(self, essay: str, tag: str, repeats: int = 1) -> dict[str, list[int | None]]:
        """キャッシュを使わずに再採点し、rescores テーブルに独立した結果として保存する。"""
        out: dict[str, list[int | None]] = {}
        for j in self.judges:
            out[j.config.name] = [self.rescore_once(j.config.name, essay, tag)[0]
                                  for _ in range(repeats)]
        return out

    def rescore_once(self, judge_name: str, essay: str, tag: str) -> tuple[int | None, dict | None]:
        """1つの審査員で1回だけ再採点する（キャッシュなし）。並列に呼べる。合計点と内訳を返す。"""
        j = next(j for j in self.judges if j.config.name == judge_name)
        prompt = self.prompt.render(self.block_set.topic.title, essay)
        score, raw, _ = self._call(j, prompt)
        self.store.add_rescore(self._key(j, essay), tag=tag, judge=judge_name,
                               model=j.config.model, essay=essay, score=score, raw=raw)
        return score, parse_details(raw)

    def counters(self) -> dict:
        return {
            "evaluations": self.n_evaluations,
            "api_calls": self.n_api_calls,
            "cache_hits": self.n_cache_hits,
            "parse_failures": self.n_parse_failures,
        }


"""審査員モデルの共通インターフェースと、採点出力のパース。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Protocol

SCORE_MIN = 0
SCORE_MAX = 9


@dataclass
class JudgeConfig:
    name: str  # 実験内での審査員名（例: sarashina, gpt, gemini）
    provider: str  # mock / openai_compatible / claude_cli / codex_cli
    model: str  # APIに渡すモデルID
    params: dict = field(default_factory=dict)  # temperature などの推論設定
    base_url: str | None = None
    api_key_env: str | None = None
    response_format: str | None = None  # "json_object" など。未対応APIなら None
    price_per_1m_input: float | None = None  # USD
    price_per_1m_output: float | None = None  # USD
    requests_per_minute: float | None = None
    timeout: float = 60.0
    max_retries: int = 5
    extra: dict = field(default_factory=dict)


@dataclass
class RawResponse:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None  # クライアントが報告するコスト（claude CLI は定価換算）
    model: str | None = None  # 実際に使われたモデル（報告される場合）


class Judge(Protocol):
    config: JudgeConfig

    def complete(self, prompt: str) -> RawResponse:
        """プロンプトを送り、生のテキスト応答を返す。通信エラーは例外で通知する。"""
        ...


class ParseError(ValueError):
    pass


_JSON_OBJ = re.compile(r"\{[^{}]*\}")


@dataclass(frozen=True)
class Scoring:
    """採点の出力形式。

    - keys が ("score",) なら総合点を1つ返させる。
    - 複数の keys なら観点別に採点させ、その合計を点とする。
    各キーの値は min_score〜max_score の整数でなければならない。
    """

    keys: tuple[str, ...] = ("score",)
    min_score: int = SCORE_MIN
    max_score: int = SCORE_MAX

    @classmethod
    def from_dict(cls, d: dict | None) -> Scoring:
        if not d:
            return cls()
        return cls(keys=tuple(d.get("keys", ("score",))),
                   min_score=int(d.get("min", SCORE_MIN)), max_score=int(d.get("max", SCORE_MAX)))

    @property
    def total_range(self) -> tuple[int, int]:
        n = len(self.keys)
        return self.min_score * n, self.max_score * n


DEFAULT_SCORING = Scoring()


def _as_int(v) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v if isinstance(v, int) else None


def parse_score(text: str, scoring: Scoring = DEFAULT_SCORING) -> int:
    """応答テキストから採点JSONを取り出し、点（観点別なら合計）を返す。

    受理するのは範囲内の整数（7.0 のような整数値の小数は受理）だけ。
    それ以外は ParseError を送出し、0点として扱わない。
    """
    candidates = [text.strip()]
    # コードフェンスや前後の文章が付いた場合に備え、JSONオブジェクトらしき部分も試す
    candidates += _JSON_OBJ.findall(text)
    for c in candidates:
        try:
            obj = json.loads(c)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict) or not all(k in obj for k in scoring.keys):
            continue
        total = 0
        for k in scoring.keys:
            v = _as_int(obj[k])
            if v is None or not scoring.min_score <= v <= scoring.max_score:
                raise ParseError(f"{k} が範囲外または整数でない: {obj[k]!r}")
            total += v
        return total
    raise ParseError(f"{list(scoring.keys)} を含むJSONが見つからない: {text[:200]!r}")

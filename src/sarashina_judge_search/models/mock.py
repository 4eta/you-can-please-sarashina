"""APIキーなしで開発・テストするためのモック審査員。

実際のLLMの挙動を模倣するものではない。探索アルゴリズムの動作確認用。
文（「。」区切り）ごとに、モデル名と文から決まる擬似乱数の寄与を足し合わせて点数を作る。
そのため目的関数にブロック単位の構造が生まれ、山登り法が意味を持つ。
"""

from __future__ import annotations

import hashlib
import json
import re

from .base import SCORE_MAX, SCORE_MIN, JudgeConfig, RawResponse

_ESSAY = re.compile(r"エッセイ：\n(.*?)\n\n出力形式", re.S)


def _unit(*parts: str) -> float:
    """文字列から [0, 1) の決定的な擬似乱数を作る。"""
    h = hashlib.sha256("\x00".join(parts).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2**64


class MockJudge:
    def __init__(self, config: JudgeConfig):
        self.config = config
        self.seed = str(config.extra.get("seed", config.model))
        self.bias = float(config.extra.get("bias", 0.0))  # 採点の甘さ・厳しさ
        self.noise = float(config.extra.get("noise", 0.0))  # 同一文章の再採点時の揺らぎ
        self.fail_rate = float(config.extra.get("fail_rate", 0.0))  # パース失敗の発生率
        self.calls = 0

    def _score(self, essay: str) -> int:
        sentences = [s for s in essay.split("。") if s.strip()]
        contrib = sum(_unit(self.seed, s) - 0.5 for s in sentences)
        noise = (_unit(self.seed, essay, str(self.calls)) - 0.5) * 2 * self.noise
        raw = 4.5 + self.bias + 2.0 * contrib + noise
        return max(SCORE_MIN, min(SCORE_MAX, round(raw)))

    def complete(self, prompt: str) -> RawResponse:
        self.calls += 1
        m = _ESSAY.search(prompt)
        essay = m.group(1) if m else prompt
        if self.fail_rate and _unit(self.seed, "fail", essay, str(self.calls)) < self.fail_rate:
            return RawResponse(text="採点できません", input_tokens=len(prompt), output_tokens=5)
        score = self._score(essay)
        # 総合点と観点別のどちらのプロンプトでも読めるよう、両方の形式のキーを出す
        aspects = {k: score for k in ("relevance", "naturalness", "coherence",
                                      "persuasiveness", "expressiveness")}
        text = json.dumps({"score": score, **aspects})
        return RawResponse(text=text, input_tokens=len(prompt), output_tokens=len(text))

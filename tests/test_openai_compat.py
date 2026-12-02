"""OpenAI互換クライアントを、実際の通信なしで検証する。"""

import json

import httpx
import pytest

from sarashina_judge_search.models import JudgeConfig
from sarashina_judge_search.models import openai_compat as oc


def _judge(handler, **kw) -> oc.OpenAICompatJudge:
    cfg = JudgeConfig(name="x", provider="openai_compatible", model="m",
                      base_url="https://example.invalid/v1", params={"temperature": 0},
                      response_format="json_object", max_retries=2, **kw)
    return oc.OpenAICompatJudge(cfg, client=httpx.Client(transport=httpx.MockTransport(handler)))


def _ok(text='{"score": 6}'):
    return httpx.Response(200, json={
        "choices": [{"message": {"content": text}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 5}})


def test_payload_and_parse():
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["body"] = json.loads(req.content)
        return _ok()

    r = _judge(handler).complete("プロンプト")
    assert seen["url"] == "https://example.invalid/v1/chat/completions"
    assert seen["body"]["model"] == "m" and seen["body"]["temperature"] == 0
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert r.text == '{"score": 6}' and r.input_tokens == 100 and r.output_tokens == 5


def test_retries_on_429(monkeypatch):
    monkeypatch.setattr(oc.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(429, headers={"retry-after": "1"}) if calls["n"] < 3 else _ok()

    assert _judge(handler).complete("p").text == '{"score": 6}'
    assert calls["n"] == 3


def test_gives_up_after_max_retries(monkeypatch):
    monkeypatch.setattr(oc.time, "sleep", lambda s: None)
    with pytest.raises(oc.APIError):
        _judge(lambda req: httpx.Response(503)).complete("p")


def test_non_retryable_error_raises_immediately():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(400, text="bad param")

    with pytest.raises(oc.APIError, match="400"):
        _judge(handler).complete("p")
    assert calls["n"] == 1


def test_missing_api_key(monkeypatch):
    monkeypatch.delenv("NO_SUCH_KEY_FOR_TEST", raising=False)
    cfg = JudgeConfig(name="x", provider="openai_compatible", model="m",
                      base_url="https://example.invalid/v1", api_key_env="NO_SUCH_KEY_FOR_TEST")
    with pytest.raises(RuntimeError, match="NO_SUCH_KEY_FOR_TEST"):
        oc.OpenAICompatJudge(cfg)

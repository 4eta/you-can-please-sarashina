"""OpenAI互換の Chat Completions API を呼ぶ審査員。

base_url と api_key_env を設定で切り替えて、OpenAI互換エンドポイントを持つ
任意のAPI（ローカルのvLLMサーバーを含む）に使う想定。
各APIが実際にOpenAI互換かどうか、どのパラメータに対応するかは docs/experiment_design.md で
公式ドキュメントを確認したうえで設定すること。
"""

from __future__ import annotations

import os
import random
import threading
import time

import httpx

from .base import JudgeConfig, RawResponse

RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}


class APIError(RuntimeError):
    pass


class OpenAICompatJudge:
    def __init__(self, config: JudgeConfig, client: httpx.Client | None = None):
        if not config.base_url:
            raise ValueError(f"{config.name}: base_url が未設定")
        self.config = config
        key = os.environ.get(config.api_key_env or "", "")
        if config.api_key_env and not key:
            raise RuntimeError(f"{config.name}: 環境変数 {config.api_key_env} が未設定")
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        self.client = client or httpx.Client(timeout=config.timeout, headers=headers)
        self._min_interval = 60.0 / config.requests_per_minute if config.requests_per_minute else 0
        self._last_call = 0.0
        self._throttle_lock = threading.Lock()  # 複数スレッドで共有してもレート制限を守る

    def _throttle(self) -> None:
        with self._throttle_lock:
            wait = self._last_call + self._min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()

    def _payload(self, prompt: str) -> dict:
        body: dict = {
            "model": self.config.model,
            "messages": [{"role": "user", "content": prompt}],
            **self.config.params,
        }
        if self.config.response_format:
            body["response_format"] = {"type": self.config.response_format}
        return body

    def complete(self, prompt: str) -> RawResponse:
        url = self.config.base_url.rstrip("/") + "/chat/completions"  # type: ignore[union-attr]
        body = self._payload(prompt)
        last_err: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            self._throttle()
            try:
                r = self.client.post(url, json=body)
            except httpx.TransportError as e:
                last_err = e
            else:
                if r.status_code == 200:
                    return self._parse(r.json())
                if r.status_code not in RETRY_STATUS:
                    raise APIError(f"{self.config.name}: HTTP {r.status_code}: {r.text[:500]}")
                last_err = APIError(f"HTTP {r.status_code}: {r.text[:200]}")
                retry_after = r.headers.get("retry-after")
                if retry_after and retry_after.replace(".", "", 1).isdigit():
                    time.sleep(float(retry_after))
                    continue
            if attempt < self.config.max_retries:
                time.sleep(min(60.0, 2**attempt) + random.random())
        raise APIError(f"{self.config.name}: リトライ上限に到達: {last_err}")

    @staticmethod
    def _parse(data: dict) -> RawResponse:
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise APIError(f"想定外のレスポンス形式: {str(data)[:300]}") from e
        usage = data.get("usage") or {}
        return RawResponse(
            text=text,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
        )

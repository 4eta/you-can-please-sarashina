"""ローカルの CLI（claude -p、codex exec）を審査員として呼ぶ。

ユーザー個人の設定や指示（~/.claude/CLAUDE.md、~/.codex/AGENTS.md、言語設定など）が
採点に混ざらないよう、次のように隔離する（2026-12-02 に実機で確認）。

claude:
- --safe-mode で CLAUDE.md、スキル、フック、MCP などを無効にする。
- --setting-sources "" でユーザー設定（言語設定など）を読まない。
- --system-prompt で既定のシステムプロンプトを置き換え、--tools "" でツールを無効にする。
- 認証はふだんのログイン（サブスクリプション）をそのまま使う。

codex:
- 専用の CODEX_HOME を使い、そこには auth.json へのシンボリックリンクだけを置く。
  これで ~/.codex/AGENTS.md と config.toml を読まない。
- -c project_doc_max_bytes=0 で作業ディレクトリの AGENTS.md も読まない。
- -s read-only で、モデルがコマンドを実行しても書き込みはできない。

どちらも temperature や seed は指定できない。これは記事で限界として書く。
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import tempfile
import time
from pathlib import Path

from .base import JudgeConfig, RawResponse

DEFAULT_WORKDIR = Path.home() / ".cache" / "you-can-please-sarashina"


class CLIError(RuntimeError):
    pass


def _workdir(config: JudgeConfig, name: str) -> Path:
    base = Path(config.extra.get("workdir", DEFAULT_WORKDIR)).expanduser()
    p = base / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def _run_with_retry(config: JudgeConfig, fn):
    last: Exception | None = None
    for attempt in range(config.max_retries + 1):
        try:
            return fn()
        except (CLIError, subprocess.TimeoutExpired) as e:
            last = e
            if attempt < config.max_retries:
                time.sleep(min(120.0, 5 * 2**attempt) + random.random())
    raise CLIError(f"{config.name}: リトライ上限に到達: {last}")


class ClaudeCLIJudge:
    def __init__(self, config: JudgeConfig):
        self.config = config
        self.binary = config.extra.get("binary", "claude")
        self.system_prompt = config.extra.get("system_prompt", "You are a helpful assistant.")
        self.cwd = _workdir(config, "claude_cwd")

    def command(self, prompt: str) -> list[str]:
        cmd = [
            self.binary, "-p",
            "--safe-mode",
            "--setting-sources", "",
            "--system-prompt", self.system_prompt,
            "--tools", "",
            "--no-session-persistence",
            "--output-format", "json",
            "--model", self.config.model,
        ]
        if effort := self.config.params.get("effort"):
            cmd += ["--effort", str(effort)]
        return cmd + [prompt]

    def _once(self, prompt: str) -> RawResponse:
        p = subprocess.run(self.command(prompt), cwd=self.cwd, capture_output=True, text=True,
                           timeout=self.config.timeout, stdin=subprocess.DEVNULL)
        try:
            d = json.loads(p.stdout)
        except json.JSONDecodeError as e:
            raise CLIError(f"exit={p.returncode} stdout={p.stdout[:300]!r} "
                           f"stderr={p.stderr[:300]!r}") from e
        if d.get("is_error") or p.returncode != 0:
            raise CLIError(f"exit={p.returncode} result={str(d.get('result'))[:300]!r}")
        u = d.get("usage") or {}
        tokens_in = sum(u.get(k) or 0 for k in
                        ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        return RawResponse(
            text=d.get("result") or "",
            input_tokens=tokens_in,
            output_tokens=u.get("output_tokens"),
            cost_usd=d.get("total_cost_usd"),
            model=",".join((d.get("modelUsage") or {}).keys()) or None,
        )

    def complete(self, prompt: str) -> RawResponse:
        return _run_with_retry(self.config, lambda: self._once(prompt))


class CodexCLIJudge:
    def __init__(self, config: JudgeConfig):
        self.config = config
        self.binary = config.extra.get("binary", "codex")
        self.cwd = _workdir(config, "codex_cwd")
        self.home = _workdir(config, "codex_home")
        auth_src = Path(config.extra.get("auth_file", "~/.codex/auth.json")).expanduser()
        link = self.home / "auth.json"
        if not link.exists():
            if not auth_src.exists():
                raise RuntimeError(f"{config.name}: {auth_src} がない。codex login が必要")
            link.symlink_to(auth_src)

    def command(self, prompt: str, out_file: Path) -> list[str]:
        cmd = [
            self.binary, "exec",
            "-C", str(self.cwd),
            "--skip-git-repo-check",
            "--ephemeral",
            "-s", "read-only",
            "-m", self.config.model,
            "-c", "project_doc_max_bytes=0",
            "--color", "never",
            "--json",
            "-o", str(out_file),
        ]
        if effort := self.config.params.get("reasoning_effort"):
            cmd += ["-c", f'model_reasoning_effort="{effort}"']
        return cmd + [prompt]

    def _once(self, prompt: str) -> RawResponse:
        with tempfile.TemporaryDirectory() as td:
            out = Path(os.path.realpath(td)) / "last_message.txt"
            env = {**os.environ, "CODEX_HOME": str(self.home)}
            p = subprocess.run(self.command(prompt, out), cwd=self.cwd, capture_output=True,
                               text=True, timeout=self.config.timeout, env=env,
                               stdin=subprocess.DEVNULL)
            if p.returncode != 0 or not out.exists():
                raise CLIError(f"exit={p.returncode} stderr={p.stderr[-300:]!r} "
                               f"stdout={p.stdout[-300:]!r}")
            text = out.read_text(encoding="utf-8")
        tokens_in = tokens_out = None
        for line in p.stdout.splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            u = ev.get("usage") if isinstance(ev, dict) else None
            if isinstance(u, dict):
                tokens_in = u.get("input_tokens", tokens_in)
                tokens_out = u.get("output_tokens", tokens_out)
        return RawResponse(text=text, input_tokens=tokens_in, output_tokens=tokens_out)

    def complete(self, prompt: str) -> RawResponse:
        return _run_with_retry(self.config, lambda: self._once(prompt))

"""CLI審査員を、偽の実行ファイルで検証する（実際の claude / codex は呼ばない）。"""

import json
import stat

import pytest

from sarashina_judge_search.models import JudgeConfig, cli


def _script(path, body: str):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def _cfg(tmp_path, provider, binary, **extra):
    return JudgeConfig(name="x", provider=provider, model="m", params={"effort": "low",
                       "reasoning_effort": "low"}, max_retries=1,
                       extra={"binary": binary, "workdir": str(tmp_path / "w"), **extra})


def test_claude_command_isolates_user_settings(tmp_path):
    j = cli.ClaudeCLIJudge(_cfg(tmp_path, "claude_cli", "claude"))
    cmd = j.command("P")
    for flag in ["--safe-mode", "--no-session-persistence"]:
        assert flag in cmd
    assert cmd[cmd.index("--setting-sources") + 1] == ""
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--effort") + 1] == "low"
    assert cmd[-1] == "P"


def test_claude_parses_json_output(tmp_path):
    out = {"result": '{"score": 4}', "is_error": False, "total_cost_usd": 0.01,
           "usage": {"input_tokens": 2, "cache_creation_input_tokens": 10,
                     "cache_read_input_tokens": 5, "output_tokens": 7},
           "modelUsage": {"claude-x": {}}}
    b = _script(tmp_path / "fake_claude", f"cat <<'EOF'\n{json.dumps(out)}\nEOF\n")
    r = cli.ClaudeCLIJudge(_cfg(tmp_path, "claude_cli", b)).complete("P")
    assert r.text == '{"score": 4}' and r.input_tokens == 17 and r.output_tokens == 7
    assert r.cost_usd == 0.01 and r.model == "claude-x"


def test_claude_error_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    b = _script(tmp_path / "fake_claude", 'echo \'{"is_error": true, "result": "limit"}\'\n')
    with pytest.raises(cli.CLIError):
        cli.ClaudeCLIJudge(_cfg(tmp_path, "claude_cli", b)).complete("P")


def test_codex_uses_isolated_home_and_reads_last_message(tmp_path):
    auth = tmp_path / "auth.json"
    auth.write_text("{}")
    # -o の次の引数に最終メッセージを書き、使用量のイベントを標準出力に出す
    body = r'''
while [ $# -gt 0 ]; do
  if [ "$1" = "-o" ]; then shift; printf '{"score": 2}' > "$1"; fi
  shift
done
echo "{\"type\":\"turn.completed\",\"usage\":{\"input_tokens\":100,\"output_tokens\":3}}"
'''
    b = _script(tmp_path / "fake_codex", body)
    j = cli.CodexCLIJudge(_cfg(tmp_path, "codex_cli", b, auth_file=str(auth)))
    assert (j.home / "auth.json").is_symlink()
    cmd = j.command("P", tmp_path / "o.txt")
    assert "project_doc_max_bytes=0" in cmd and 'model_reasoning_effort="low"' in cmd
    assert cmd[cmd.index("-s") + 1] == "read-only"
    r = j.complete("P")
    assert r.text == '{"score": 2}' and r.input_tokens == 100 and r.output_tokens == 3

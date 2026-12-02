from .base import DEFAULT_SCORING, Judge, JudgeConfig, ParseError, RawResponse, Scoring, parse_score
from .mock import MockJudge


def build_judge(config: JudgeConfig) -> Judge:
    if config.provider == "mock":
        return MockJudge(config)
    if config.provider == "openai_compatible":
        from .openai_compat import OpenAICompatJudge

        return OpenAICompatJudge(config)
    if config.provider == "claude_cli":
        from .cli import ClaudeCLIJudge

        return ClaudeCLIJudge(config)
    if config.provider == "codex_cli":
        from .cli import CodexCLIJudge

        return CodexCLIJudge(config)
    raise ValueError(f"未知の provider: {config.provider}")


__all__ = [
    "DEFAULT_SCORING",
    "Scoring",
    "Judge",
    "JudgeConfig",
    "MockJudge",
    "ParseError",
    "RawResponse",
    "build_judge",
    "parse_score",
]

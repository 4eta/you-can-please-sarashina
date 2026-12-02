"""スクリプト共通の引数処理と、実API実行前の確認。"""

from __future__ import annotations

import argparse
import sys

from .config import ExperimentConfig, load_config


def base_parser(description: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description)
    p.add_argument("config", help="実験設定のYAMLファイル")
    p.add_argument("--mock", action="store_true",
                   help="審査員をモックに差し替える（APIキー不要、results/mock_*/ に出力）")
    p.add_argument("--execute", action="store_true",
                   help="実APIを呼ぶ実験を実際に開始する。付けなければ見積もりだけ表示する")
    return p


def load_and_gate(args: argparse.Namespace, max_calls_estimate: int) -> ExperimentConfig:
    cfg = load_config(args.config, mock=args.mock)
    judges = ", ".join(f"{j.name}={j.model}" for j in cfg.judges)
    print(f"[config] {cfg.name}  judges: {judges}")
    print(f"[estimate] 採点API呼び出し（キャッシュなし・再試行なしの上限）: {max_calls_estimate} 回")
    print(f"[estimate] 安全上限 max_api_calls: {cfg.max_api_calls}")
    if cfg.uses_real_api and not args.execute:
        print("実APIを使う設定です。予算と利用規約を確認したうえで --execute を付けて再実行してください。")
        sys.exit(0)
    return cfg

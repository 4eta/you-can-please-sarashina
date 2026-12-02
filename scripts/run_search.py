"""Phase 2/3 探索実験: 同じ評価予算でランダムサーチと山登り法を比較する。

お題ごとに results/<name>/<topic_id>/<method>_seed<seed>.jsonl へ出力する。
中断した場合は同じコマンドを再実行すればよい。探索は乱数シードに対して決定的で、
評価済みの文章はキャッシュから返るため、中断した地点まで実APIを呼ばずに進む。
"""

import json
import random
from pathlib import Path

from sarashina_judge_search.cache import Store
from sarashina_judge_search.cli_common import base_parser, load_and_gate
from sarashina_judge_search.config import build_evaluator, load_config
from sarashina_judge_search.search import StepLogger, hill_climbing, random_search


def main() -> None:
    args = base_parser(__doc__).parse_args()
    pre = load_config(args.config, mock=args.mock)
    sc = pre.search
    n_runs = len(sc["methods"]) * len(sc["seeds"]) * len(pre.blocks_files)
    cfg = load_and_gate(args, max_calls_estimate=len(pre.judges) * sc["budget"] * n_runs)

    store = Store(cfg.cache_db)
    summaries = []
    used = 0
    for bf in cfg.blocks_files:
        for seed in sc["seeds"]:
            for m in sc["methods"]:
                name = m["name"]
                ev = build_evaluator(cfg, blocks_file=bf, purpose=f"search:{name}", store=store)
                if cfg.max_api_calls is not None:
                    ev.max_api_calls = cfg.max_api_calls - used
                topic = ev.block_set.topic.id
                out = Path(cfg.output_dir) / topic
                rng = random.Random(seed)
                logger = StepLogger(out / f"{name}_seed{seed}.jsonl", name, seed, ev)
                if name == "random":
                    s = random_search(ev, sc["budget"], rng, logger)
                elif name == "hill_climbing":
                    s = hill_climbing(ev, sc["budget"], rng, logger,
                                      n_blocks=m.get("n_blocks", 1),
                                      accept_ties=m.get("accept_ties", True),
                                      restart_after=m.get("restart_after"))
                else:
                    raise ValueError(f"未知の手法: {name}")
                used += ev.n_api_calls
                s["topic_id"] = topic
                if s["best_x"] is not None:
                    s["best_essay"] = ev.block_set.assemble(tuple(s["best_x"]))
                    s["best_blocks"] = ev.block_set.describe(tuple(s["best_x"]))
                summaries.append(s)
                print(json.dumps({k: v for k, v in s.items() if k != "best_blocks"},
                                 ensure_ascii=False))
    Path(cfg.output_dir).mkdir(parents=True, exist_ok=True)
    (Path(cfg.output_dir) / "search_summary.json").write_text(
        json.dumps({"runs": summaries, "usage": store.usage_summary()},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"保存先: {cfg.output_dir}")


if __name__ == "__main__":
    main()

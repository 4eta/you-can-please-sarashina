"""探索実験: 同じ評価予算でランダムサーチと山登り法を比較する。

設定の search.runs に試行を並べる。各試行は次のキーを持つ。
- label: 出力ファイル名に使う名前
- method: random / hill_climbing
- objective: 目的関数の上書き（例: {kind: neg_gap}）。省略時は設定全体の objective
- seed: 乱数シード（省略時は search.seed）
出力: results/<name>/<topic_id>/<label>.jsonl（1評価ごとに文章全文と内訳を記録）

試行は search.parallel_runs 本まで並列に走らせる。審査員は全試行で共有するので、
レート制限も全体で守られる。同じ文章の同時採点はキーごとのロックで防ぐ。

中断した場合は同じコマンドを再実行すればよい。探索は乱数シードに対して決定的で、
評価済みの文章はキャッシュから返るため、中断した地点まで実APIを呼ばずに進む。
ただし並列実行では、試行間で評価順が入れ替わっても結果は変わらない（各試行は独立）。
"""

import json
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sarashina_judge_search.cache import Store
from sarashina_judge_search.cli_common import base_parser, load_and_gate
from sarashina_judge_search.config import build_evaluator, build_objective, load_config
from sarashina_judge_search.models import build_judge
from sarashina_judge_search.search import StepLogger, hill_climbing, random_search


def main() -> None:
    args = base_parser(__doc__).parse_args()
    pre = load_config(args.config, mock=args.mock)
    sc = pre.search
    runs = sc["runs"]
    n_evals = sc["budget"] * len(runs) * len(pre.blocks_files)
    cfg = load_and_gate(args, max_calls_estimate=len(pre.judges) * n_evals)

    store = Store(cfg.cache_db)
    judges = [build_judge(j) for j in cfg.judges]

    def run_one(bf: str, spec: dict) -> dict:
        label, method = spec["label"], spec["method"]
        seed = spec.get("seed", sc.get("seed", 0))
        topic_id = json.loads(Path(bf).read_text(encoding="utf-8"))["topic_id"]
        objective = build_objective(cfg, topic_id, spec.get("objective"))
        ev = build_evaluator(cfg, blocks_file=bf, purpose=f"search:{label}", store=store,
                             judges=judges, objective=objective)
        ev.max_api_calls = None  # 全体の上限は下で見積もり済み。試行ごとには制限しない
        out = Path(cfg.output_dir) / topic_id
        logger = StepLogger(out / f"{label}.jsonl", method, seed, ev)
        rng = random.Random(seed)
        if method == "random":
            s = random_search(ev, sc["budget"], rng, logger)
        elif method == "hill_climbing":
            s = hill_climbing(ev, sc["budget"], rng, logger,
                              accept_ties=spec.get("accept_ties", True))
        else:
            raise ValueError(f"未知の手法: {method}")
        s.update({"label": label, "topic_id": topic_id, "objective": spec.get("objective")})
        if s["best_x"] is not None:
            s["best_essay"] = ev.block_set.assemble(tuple(s["best_x"]))
            s["best_blocks"] = ev.block_set.describe(tuple(s["best_x"]))
        print(json.dumps({k: v for k, v in s.items() if k not in ("best_blocks", "best_essay")},
                         ensure_ascii=False), flush=True)
        return s

    jobs = [(bf, spec) for bf in cfg.blocks_files for spec in runs]
    with ThreadPoolExecutor(max_workers=sc.get("parallel_runs", 1)) as pool:
        summaries = list(pool.map(lambda a: run_one(*a), jobs))

    Path(cfg.output_dir).mkdir(parents=True, exist_ok=True)
    (Path(cfg.output_dir) / "search_summary.json").write_text(
        json.dumps({"runs": summaries, "usage": store.usage_summary()},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"保存先: {cfg.output_dir}")


if __name__ == "__main__":
    main()

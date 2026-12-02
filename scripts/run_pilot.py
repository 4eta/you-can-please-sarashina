"""Phase 1 予備実験: ランダムな文章を全審査員で採点し、分布・相関・再採点の安定性を調べる。

お題ごとに results/<name>/<topic_id>/ へ出力する。
"""

import json
import random
from pathlib import Path

from sarashina_judge_search.analysis import pilot_summary
from sarashina_judge_search.cache import Store
from sarashina_judge_search.cli_common import base_parser, load_and_gate
from sarashina_judge_search.config import build_evaluator, load_config
from sarashina_judge_search.objectives import NormStats


def run_topic(cfg, blocks_file: str, store: Store, max_calls: int | None) -> dict:
    pc = cfg.pilot
    n, k, reps = pc["n_essays"], pc.get("rescore_first", 0), pc.get("rescore_repeats", 0)
    ev = build_evaluator(cfg, blocks_file=blocks_file, purpose="pilot", store=store)
    ev.max_api_calls = max_calls
    bs = ev.block_set
    out = Path(cfg.output_dir) / bs.topic.id
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(pc["seed"])

    xs: list[tuple[int, ...]] = []
    while len(xs) < n:
        x = bs.random_solution(rng)
        if x not in xs:
            xs.append(x)

    records = []
    with (out / "pilot_scores.jsonl").open("w", encoding="utf-8") as f:
        for i, x in enumerate(xs):
            r = ev.evaluate(x)
            rec = {"i": i, "topic_id": bs.topic.id, "x": list(x), "blocks": bs.describe(x),
                   "essay": r.essay, "char_count": r.char_count, "scores": r.scores,
                   "objective": r.objective, "api_calls": r.api_calls,
                   "cache_hits": r.cache_hits}
            records.append(rec)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"[{bs.topic.id} {i + 1}/{n}] {r.scores} std={r.objective}")

    rescores = []
    for i in range(min(k, len(xs))):
        rs = ev.rescore_text(records[i]["essay"], tag=f"pilot_rescore_{bs.topic.id}_{i}",
                             repeats=reps)
        rescores.append({"i": i, "original": records[i]["scores"], "rescores": rs})
        print(f"[{bs.topic.id} rescore {i}] original={records[i]['scores']} rescores={rs}")
    (out / "pilot_rescores.json").write_text(
        json.dumps(rescores, ensure_ascii=False, indent=2), encoding="utf-8")

    complete = [r for r in records if all(v is not None for v in r["scores"].values())]
    if complete:
        NormStats.from_samples(
            {j: [float(r["scores"][j]) for r in complete] for j in records[0]["scores"]}
        ).save(out / "norm_stats.json")

    summary = pilot_summary(records)
    summary["topic_id"] = bs.topic.id
    summary["counters"] = ev.counters()
    summary["prompt_version"] = ev.prompt.version
    summary["judges"] = [{"name": j.name, "model": j.model, "params": j.params}
                         for j in cfg.judges]
    (out / "pilot_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[{bs.topic.id}] {json.dumps(summary['counters'], ensure_ascii=False)} -> {out}")
    return summary["counters"]


def main() -> None:
    args = base_parser(__doc__).parse_args()
    pre = load_config(args.config, mock=args.mock)
    pc = pre.pilot
    per_topic = pc["n_essays"] + pc.get("rescore_first", 0) * pc.get("rescore_repeats", 0)
    cfg = load_and_gate(
        args, max_calls_estimate=len(pre.judges) * per_topic * len(pre.blocks_files))
    store = Store(cfg.cache_db)
    used = 0
    for bf in cfg.blocks_files:
        remaining = None if cfg.max_api_calls is None else cfg.max_api_calls - used
        used += run_topic(cfg, bf, store, remaining)["api_calls"]
    usage = store.usage_summary()
    (Path(cfg.output_dir) / "usage.json").write_text(
        json.dumps(usage, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(usage, ensure_ascii=False))


if __name__ == "__main__":
    main()

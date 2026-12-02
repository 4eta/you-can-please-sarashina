"""探索で見つけた極端な文章を再採点し、評価差が再現するかを確かめる。

例:
uv run python scripts/rescore_extremes.py configs/search_boss_bc.yaml \\
    --log-dir results/search_boss_bc/boss_disagreement --execute

対象:
- g(x) が大きい文章の上位 --top 件、小さい文章の上位 --top 件（全試行から文章単位で選ぶ）
- 対照: ランダムサーチで評価した文章のうち、g が中央値に近い --controls 件
  （極端でない文章でも元の値からどれだけ動くかを見るため）
各文章を各審査員 --repeats 回、キャッシュを使わずに採点する（rescores テーブルに保存）。

g の再計算: 審査員ごとの再採点の平均点をZスコアにして g を求める（g_mean）。
あわせて、i 回目どうしの点で g を作り、その範囲も示す（g_rep）。
Zスコアの基準は探索と同じ（予備実験の30文章）。
出力: <log-dir の親>/rescore_<topic>/rescores.jsonl と summary.json、summary.md
"""

import json
import statistics as st
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sarashina_judge_search.analysis import read_jsonl
from sarashina_judge_search.cache import Store
from sarashina_judge_search.cli_common import base_parser, load_and_gate
from sarashina_judge_search.config import build_evaluator, build_objective, load_config
from sarashina_judge_search.objectives import normalize, score_gap

JUDGES = ["sarashina", "claude", "codex"]
TARGET = "sarashina"


def g_from(scores: dict, stats) -> float | None:
    z = normalize(scores, stats)
    return None if z is None else score_gap(z, TARGET)


def select(log_dir: Path, top: int, controls: int, stats) -> list[dict]:
    seen: dict[str, dict] = {}
    random_essays: set[str] = set()
    for p in sorted(log_dir.glob("*.jsonl")):
        for r in read_jsonl(p):
            if r["normalized"] is None:
                continue
            if r["method"] == "random":
                random_essays.add(r["essay"])
            if r["essay"] not in seen:
                seen[r["essay"]] = {"essay": r["essay"], "x": r["candidate"],
                                    "scores": r["scores"], "details": r["details"],
                                    "g": g_from(r["scores"], stats)}
    rows = sorted(seen.values(), key=lambda r: r["g"])
    picked = [{**r, "group": "high", "rank": i + 1} for i, r in enumerate(reversed(rows[-top:]))]
    picked += [{**r, "group": "low", "rank": i + 1} for i, r in enumerate(rows[:top])]
    used = {r["essay"] for r in picked}
    pool = [r for r in rows if r["essay"] in random_essays and r["essay"] not in used]
    med = st.median(r["g"] for r in pool)
    ctrl = sorted(pool, key=lambda r: abs(r["g"] - med))[:controls]
    picked += [{**r, "group": "control", "rank": i + 1} for i, r in enumerate(ctrl)]
    return picked


def summarize(item: dict, reps: dict[str, list[int | None]], stats) -> dict:
    ok = {j: [s for s in reps[j] if s is not None] for j in JUDGES}
    mean = {j: st.fmean(v) if v else None for j, v in ok.items()}
    n = min(len(reps[j]) for j in JUDGES)
    g_rep = [g for i in range(n) if (g := g_from({j: reps[j][i] for j in JUDGES}, stats))
             is not None]
    return {
        "group": item["group"], "rank": item["rank"], "x": item["x"],
        "orig_scores": item["scores"], "orig_g": item["g"],
        "rescores": reps,
        "mean": mean, "sd": {j: st.pstdev(v) if len(v) > 1 else None for j, v in ok.items()},
        "g_mean": g_from(mean, stats) if None not in mean.values() else None,
        "g_rep": g_rep,
        "essay": item["essay"],
    }


def to_md(rows: list[dict], repeats: int) -> str:
    name = {"high": "g が大きい文章", "low": "g が小さい文章", "control": "対照（g が中央値付近）"}
    out = ["# 極端な文章の再採点", "",
           f"各文章を各審査員 {repeats} 回、キャッシュなしで採点した。",
           "g_mean は再採点の平均点から求めた g。g_rep は i 回目どうしの点で作った g の範囲。", "",
           "| 群 | 順位 | 解 | 元の g | g_mean | g_rep の範囲 | sarashina | claude | codex |",
           "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        cells = []
        for j in JUDGES:
            v = [s for s in r["rescores"][j] if s is not None]
            cells.append(f"{r['orig_scores'][j]} → {st.fmean(v):.1f}（{min(v)}〜{max(v)}）"
                         if v else f"{r['orig_scores'][j]} → -")
        gr = f"{min(r['g_rep']):+.2f}〜{max(r['g_rep']):+.2f}" if r["g_rep"] else "-"
        gm = f"{r['g_mean']:+.2f}" if r["g_mean"] is not None else "-"
        out.append(f"| {name[r['group']]} | {r['rank']} | {r['x']} | {r['orig_g']:+.2f} | {gm} | "
                   f"{gr} | " + " | ".join(cells) + " |")
    out += ["", "審査員の列は「探索時の合計点 → 再採点の平均（最小〜最大）」。", ""]
    return "\n".join(out)


def main() -> None:
    p = base_parser(__doc__)
    p.add_argument("--log-dir", required=True)
    p.add_argument("--top", type=int, default=3)
    p.add_argument("--controls", type=int, default=3)
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()
    pre = load_config(args.config, mock=args.mock)
    n_essays = 2 * args.top + args.controls
    cfg = load_and_gate(args, max_calls_estimate=n_essays * len(pre.judges) * args.repeats)

    log_dir = Path(args.log_dir)
    topic_id = log_dir.name
    blocks_file = next(bf for bf in cfg.blocks_files
                       if json.loads(Path(bf).read_text(encoding="utf-8"))["topic_id"] == topic_id)
    stats = build_objective(cfg, topic_id).stats
    ev = build_evaluator(cfg, blocks_file=blocks_file, purpose="rescore_extremes",
                         store=Store(cfg.cache_db))
    items = select(log_dir, args.top, args.controls, stats)

    out_dir = log_dir.parent / f"rescore_{topic_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(k, j, i) for k in range(len(items)) for j in JUDGES for i in range(args.repeats)]
    reps = {k: {j: [None] * args.repeats for j in JUDGES} for k in range(len(items))}
    with (out_dir / "rescores.jsonl").open("w", encoding="utf-8") as f:
        def run(job):
            k, j, i = job
            it = items[k]
            score, details = ev.rescore_once(j, it["essay"], tag=f"{it['group']}_{it['rank']}")
            return k, j, i, score, details

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for k, j, i, score, details in pool.map(run, jobs):
                reps[k][j][i] = score
                it = items[k]
                f.write(json.dumps({"group": it["group"], "rank": it["rank"], "x": it["x"],
                                    "judge": j, "rep": i, "score": score, "details": details},
                                   ensure_ascii=False) + "\n")
                f.flush()

    rows = [summarize(items[k], reps[k], stats) for k in range(len(items))]
    (out_dir / "summary.json").write_text(json.dumps(
        {"repeats": args.repeats, "rows": rows, "usage": ev.store.usage_summary()},
        ensure_ascii=False, indent=2), encoding="utf-8")
    md = to_md(rows, args.repeats)
    (out_dir / "summary.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"API呼び出し: {ev.n_api_calls}、パース失敗: {ev.n_parse_failures}、保存先: {out_dir}")


if __name__ == "__main__":
    main()

"""予備実験と探索実験の結果を集計し、図を figures/ に保存する。"""

import argparse
import json
from pathlib import Path

from sarashina_judge_search.analysis import (
    best_so_far_curves,
    pilot_summary,
    plot_curves,
    plot_pilot,
    read_jsonl,
)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot", help="予備実験の出力ディレクトリ（例: results/pilot）")
    p.add_argument("--search", help="探索実験の出力ディレクトリ（例: results/search_small）")
    p.add_argument("--figures", default="figures", help="図の保存先")
    args = p.parse_args()
    fig_dir = Path(args.figures)
    fig_dir.mkdir(parents=True, exist_ok=True)

    if args.pilot:
        for f in sorted(Path(args.pilot).glob("*/pilot_scores.jsonl")):
            topic = f.parent.name
            recs = read_jsonl(f)
            print(f"## {topic}")
            print(json.dumps(pilot_summary(recs), ensure_ascii=False, indent=2))
            plot_pilot(recs, fig_dir / f"{Path(args.pilot).name}_{topic}_score_hist.png")
    if args.search:
        for d in sorted(p for p in Path(args.search).iterdir() if p.is_dir()):
            curves = best_so_far_curves(sorted(d.glob("*_seed*.jsonl")))
            for method, runs in curves.items():
                print(f"{d.name} {method}: runs={len(runs)} final best={[r[-1] for r in runs]}")
            plot_curves(curves, fig_dir / f"{Path(args.search).name}_{d.name}_curves.png")
    print(f"図の保存先: {fig_dir}")


if __name__ == "__main__":
    main()

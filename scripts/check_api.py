"""Phase 0: 各審査員に1件だけ採点を依頼し、疎通と出力形式を確かめる。

キャッシュもDBも使わず、審査員ごとに1回だけ呼び、生の応答とパース結果を表示する。
"""

from sarashina_judge_search.cli_common import base_parser, load_and_gate
from sarashina_judge_search.config import build_evaluator, load_config
from sarashina_judge_search.models import parse_score


def main() -> None:
    p = base_parser(__doc__)
    p.add_argument("--judge", help="特定の審査員名だけ確認する")
    args = p.parse_args()
    pre = load_config(args.config, mock=args.mock)
    n = 1 if args.judge else len(pre.judges)
    cfg = load_and_gate(args, max_calls_estimate=n)
    if args.judge:
        cfg.judges = [j for j in cfg.judges if j.name == args.judge]
    ev = build_evaluator(cfg, blocks_file=cfg.blocks_files[0], purpose="check")
    x = tuple(0 for _ in ev.block_set.blocks)
    essay = ev.block_set.assemble(x)
    print(f"[essay] {len(essay)}字\n{essay}\n")
    for j in ev.judges:
        prompt = ev.prompt.render(ev.block_set.topic.title, essay)
        try:
            resp = j.complete(prompt)
        except Exception as e:  # noqa: BLE001
            print(f"[{j.config.name}] ERROR: {e}")
            continue
        print(f"[{j.config.name}] tokens in={resp.input_tokens} out={resp.output_tokens}")
        print(f"[{j.config.name}] raw: {resp.text[:300]!r}")
        try:
            print(f"[{j.config.name}] parsed score: {parse_score(resp.text, ev.scoring)}")
        except ValueError as e:
            print(f"[{j.config.name}] PARSE FAILED: {e}")


if __name__ == "__main__":
    main()

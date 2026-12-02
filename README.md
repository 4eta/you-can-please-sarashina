# you-can-please-sarashina

日本語エッセイを組合せ最適化で組み立てて、LLM審査員の評価が分かれる文章を探す実験コード。
Sarashina Advent Calendar 2026 の寄稿記事のために作っている。

- 企画と計画: [docs/project_plan.md](docs/project_plan.md)
- 実験仕様: [docs/experiment_design.md](docs/experiment_design.md)
- 関連研究: [docs/related_work.md](docs/related_work.md)
- 実験ログ: [docs/experiment_log.md](docs/experiment_log.md)
- 原案: [docs/theme.md](docs/theme.md)

## 仕組み

1. エッセイを6ブロック（導入、主張、理由、具体例、補足・反論、結論）に分け、各ブロックに5つの候補文を用意する。
2. 解 x = (x₁, …, x₆) から文章を組み立て、3つのLLM審査員に0〜9点で採点させる。
3. 3つのスコアの標準偏差を目的関数とし、ランダムサーチと山登り法で最大化する。

お題は「上司の意見に反対するとき、どう伝えるべきか。」と「良いLLMとは何か。」の2つ。

## セットアップ

```sh
uv sync
cp .env.example .env   # SARASHINA_API_KEY を記入する
```

## APIキーなしで動かす（モック審査員）

`--mock` を付けると、審査員がモックに置き換わる。結果は `results/mock_*` に出る。
モックは実際のLLMを模していないので、結果を記事に使ってはいけない。

```sh
uv run python scripts/run_pilot.py configs/pilot.yaml --mock
uv run python scripts/run_search.py configs/search_small.yaml --mock
uv run python scripts/analyze_results.py --pilot results/mock_pilot --search results/mock_search_small --figures results/mock_figures
```

## 実際の審査員で動かす

審査員は3つ。Sarashina は API、Claude は `claude -p`、Codex は `codex exec` で呼ぶ。
Claude Code と Codex CLI にログイン済みである必要がある。
`--execute` を付けない限り、呼び出し回数の見積もりを表示して終了する。

```sh
# Phase 0: 疎通確認（審査員ごとに1回。--judge claude などで個別に確認できる）
uv run python scripts/check_api.py configs/pilot.yaml --execute

# Phase 1: 予備実験（最大240回）
uv run python scripts/run_pilot.py configs/pilot.yaml --execute
uv run python scripts/analyze_results.py --pilot results/pilot

# Phase 2: 小規模探索（最大600回）
uv run python scripts/run_search.py configs/search_small.yaml --execute
uv run python scripts/analyze_results.py --search results/search_small
```

中断した実験は、同じコマンドを再実行すれば続きから進む。評価済みの文章はキャッシュから返る。

## 開発

```sh
uv run pytest
uv run ruff check .
```

## ディレクトリ

| パス | 内容 |
|---|---|
| `src/sarashina_judge_search/` | 本体（評価器、目的関数、キャッシュ、探索、分析） |
| `scripts/` | 実験の実行スクリプト |
| `configs/` | 実験設定と審査員設定 |
| `prompts/` | 審査プロンプトと候補文の執筆指針 |
| `data/` | お題と候補文。`reserve/` は採用前の全候補 |
| `results/` | 実験結果。キャッシュのSQLiteはコミットしない |
| `figures/` | 図 |
| `article/` | 記事原稿 |

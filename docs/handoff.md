# 引き継ぎメモ

最終更新: 2026-12-08

次に作業するエージェント向けに、現在の状態と次の作業をまとめる。
実験の詳細と数値は [experiment_log.md](experiment_log.md) にある。数値はそこから引くこと。

## 1. 現在の状態

実験は1題目（boss_disagreement）で一区切りついた。次は記事の執筆に移る。

| 段階 | 状態 | 記録 |
|---|---|---|
| 疎通確認 | 完了（3審査員） | experiment_log.md「Phase 0」 |
| 予備実験 v1（0〜9点、2題） | 完了 | 「Phase 1 予備実験」、`results/pilot/` |
| 採点方式の比較（boss のみ） | 完了。5観点×0〜9点（judge_v2_bc）を採用 | 「採点方式の比較」、`results/scoring_comparison_boss.md` |
| 探索（boss、ランダム1本・山登り最大化1本・最小化1本、各500評価） | 完了 | 「探索実験」、`results/search_boss_bc/` |
| 極端な文章の再採点 | 完了。評価差は再現した | 「極端な文章の再採点」 |
| 採点のブレと探索空間の構造 | 完了（APIなし） | 「採点のブレと探索空間の構造」 |
| 2題目（good_llm）の探索 | 未実施。依頼者の指示はまだない | - |
| アブレーション | 未実施。依頼者の指示はまだない | - |
| 記事 | 全面改稿済み（2026-12-08）。依頼者の確認待ち | `article/draft.md` |

## 2. 依頼者と決めたこと（記事に関わるもの）

- 目的関数は g(x) = z_sarashina − mean(z_claude, z_codex)。最大化と最小化の両方向で探索した。Zスコアの基準は `results/pilot_v2_bc/boss_disagreement/norm_stats.json`（予備実験の30文章）
- 本文の主張は「探索で、審査員間の評価差が大きい文章が見つかった。その差は再採点でも再現した」に絞る
- 「山登り法がランダムサーチより優れる」とは書かない。試行が1本ずつのため
- 採点のブレと再現性の数値は、記事の末尾に付録として載せる
- 突っ込まれそうなところだけ防いでおけばよい、というのが依頼者の方針。過剰な追加実験はしない

## 3. 主な結果（要点のみ。数値は実験ログで確認すること）

- Sarashina が相対的に高く評価した文章: 前半が感情的・強い断定の反論で、結論だけ「根拠と代案を示し配慮して」とまとめる構成。claude と codex は論理性と説得力を低く付けた
- Sarashina が相対的に低く評価した文章: 婉曲表現（「〜のではないだろうか」など）が重なる構成。claude も説得力と表現を低めに付けるが、Sarashina の下げ幅が大きい
- 候補1つの効果は小さく（g の差で最大約1.1。2026-12-08 に検算して訂正）、極端な差は組合せで生じているように見える
- 採点のブレ（再採点での g の標準偏差、中央値0.17）は、文章ごとの差（1.05）より小さい。1ブロック違いの文章どうしの g の相関は0.49
- 注意: 1歩ごとの移動はブレの影響を受けうる。最大化の側では、再採点後の山登り法の値とランダムサーチの最良値（1回の採点）の差はほぼない

## 4. 次の作業: 記事の修正（明日以降、依頼者と進める）

`article/draft.md` は実験前に書いた骨組みで、次の点が古い。

- 冒頭の「実験は未実施」の注記
- 3節: 審査プロンプトの紹介。採用したのは judge_v2_bc（5観点×0〜9点）
- 4節: 候補数と g(x) は更新済み。ランダムサーチとの比較の書き方は「優劣を主張しない」方針に合わせる
- 6節・7節: [未実施] の箇所を実測値で埋める。アブレーションは未実施なので、やらないなら節から外す
- 付録の骨組みは追加済み

使える図（`figures/`）
- `search_boss_bc_boss_disagreement_curves.png`（探索曲線）
- `search_boss_bc_boss_disagreement_trajectory.png`（山登り法の軌跡）
- `search_boss_bc_boss_disagreement_scatter.png`（全評価の散布図）
- `search_boss_bc_boss_disagreement_aspects.png`（観点別の比較）
- `pilot_*_score_hist.png` は v1（0〜9点）の予備実験のもの。現行方式ではない

文章例は `results/search_boss_bc/top_essays_boss_disagreement.md` にある。

## 5. 作業上の注意

- 実際の審査員を呼ぶ実験（`--execute`）は、依頼者の明示的な指示があるときだけ行う。CLI 審査員は依頼者の利用枠を消費する
- `results/cache.sqlite` は git 管理外。採点キャッシュ、再採点、API呼び出し記録が入っている。消すと途中再開と集計ができなくなるので消さない
- `.env`（SARASHINA_API_KEY）はリポジトリ直下にある。コミットしない
- 記事の文章は依頼者の文章スタイル（日本語、太字なし、絵文字なし、短い文）に従う
- 「バイアス」より「評価傾向」「選好の違い」と書く。特定モデルの結果を国産・海外LLM全般に一般化しない

## 6. 再現用のコマンド

```sh
# 探索（キャッシュがあれば API を呼ばずに再現する）
uv run python scripts/run_search.py configs/search_boss_bc.yaml --execute
# 図と上位・下位の文章一覧
uv run python scripts/plot_search.py results/search_boss_bc/boss_disagreement --figures figures
# 極端な文章の再採点（キャッシュを使わないので、実行すると API を呼ぶ）
uv run python scripts/rescore_extremes.py configs/search_boss_bc.yaml \
    --log-dir results/search_boss_bc/boss_disagreement --execute
# 採点のブレと探索空間の構造（API なし）
uv run python scripts/noise_check.py results/search_boss_bc/boss_disagreement
```

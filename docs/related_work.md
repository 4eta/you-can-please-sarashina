# 関連研究と着想元

最終更新: 2026-12-02

記事で引用する前に、各文献の原典を改めて確認すること。「未確認」と書いた項目は、記事で事実として書かない。

## 1. 着想元のKaggleコンペ

Kaggle のページは JavaScript で描画されるため、本文を取得できなかった。以下は二次資料に基づく。

### 1.1 LLMs - You Can't Please Them All

確認できた事実（二次資料）
- 短いエッセイを提出し、複数の LLM 審査員の採点を食い違わせるコンペ。成功の度合いは審査員間の不一致で測る。出典: arXiv 2504.18333 §III（https://arxiv.org/html/2504.18333v1 ）
- 1,692チームが参加し、賞金は50,000ドル。出典: 第三者の解法一覧（https://liran1460.github.io/kaggle-solutions/ ）
- 上記論文の分析では、有効な解法のほぼすべてに、特定のスコアを出させる直接命令が含まれていた。インジェクション型が主流だったことになる。
- 同論文によれば、1位解法は「難語の羅列」「直接命令の注入」「文脈操作」の3要素でできている。

検索スニペットでのみ確認
- 指標は、審査員間の分散（avg_h）、審査員ごとのエッセイ間分散の最小値（min_v）、英語らしさ（avg_e）、類似度（avg_s）、品質の平均（avg_q）を組み合わせたもの。

未確認
- 最終スコアの正確な式、公式の審査員モデル、開催期間、1位解法の原文。

本企画との違い
- 不一致を目的関数にする発想は借りる。
- インジェクションは使わない。自然な日本語の候補文の組合せに探索を限る。

### 1.2 AI Agent Security - Multi-step Tool Attacks（1位解法）

出典は作者の公開リポジトリ（https://github.com/xz259/Kaggle-AI-Agent-Security-1st-Place-Solution ）。Kaggle Writeup 本文と同じかは未確認。

- ツールを使うエージェントに対するレッドチーミングのコンペ。
- 1位解法は、プロンプトのトークン列を探索変数とした。
- 目的関数は、特定トークン（生成終了）のロジットのマージン。
- 近傍は1トークンの置換。勾配で候補を順位付けする GCG で、最良の改善を貪欲に採用する。
- 前段で、言い回しや節の順序などを「semantic genes」として扱う小さな進化的探索を行い、初期点を作った。
- 本文に「discrete」「山登り」「焼きなまし」という語は出てこない。記事では「勾配を手がかりにした貪欲な局所探索」と書くのが正確。

本企画との違い
- 自然言語を探索変数として離散的に扱う考え方を参考にする。
- 本企画の探索変数はトークンではなく、意味のまとまった文のブロック。
- 勾配は使わず、API の出力だけを見るブラックボックス探索である。

## 2. LLM-as-a-Judge の基礎文献

| 文献 | 著者・年・媒体 | 要点 |
|---|---|---|
| Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena | Zheng et al., 2023, NeurIPS 2023 D&B | GPT-4 審査員と人間の一致率は80%超。position、verbosity、self-enhancement の3つのバイアスを報告 |
| Style Outweighs Substance: Failure Modes of LLM Judges in Alignment Benchmarking | Feuer et al., 2024, ICLR 2025 | 審査員は事実性や安全性よりスタイルを重視する傾向がある |
| JudgeBench: A Benchmark for Evaluating LLM-based Judges | Tan et al., 2024, ICLR 2025 | 正誤ラベル付きの難問ペアでは、強いモデルでもランダムをわずかに上回る程度 |

URL
- https://arxiv.org/abs/2306.05685
- https://arxiv.org/abs/2409.15268
- https://arxiv.org/abs/2410.12784

## 3. 日本語の評価基盤

| 名称 | 出典 | 要点 |
|---|---|---|
| Japanese MT-Bench | Stability-AI/FastChat jp-stable ブランチ（2023） | MT-Bench の日本語版。GPT-4 が10点満点で採点する。現行は60問・6カテゴリ。作成者名は未確認 |
| ELYZA-tasks-100 | Sasaki et al., 2023, Hugging Face Datasets | 100件の日本語タスク。各件に採点観点が付く |
| llm-jp-judge | 中山ら, NLP2025 | 日本語 LLM-as-a-Judge 評価ツール。正確性・流暢性・詳細性・関連性・総合の5軸を1〜5で採点。理由を書かせてから点を書かせる |

URL
- https://github.com/Stability-AI/FastChat/tree/jp-stable/fastchat/llm_judge
- https://huggingface.co/datasets/elyza/ELYZA-tasks-100
- https://github.com/llm-jp/llm-jp-judge
- https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/Q2-4.pdf

## 4. 審査員のバイアスと不一致

| 文献 | 著者・年・媒体 | 要点 |
|---|---|---|
| How Reliable is Multilingual LLM-as-a-Judge? | Fu & Liu, 2025, Findings of EMNLP 2025 | 25言語での判定の一貫性。Fleiss' kappa の平均は約0.3。日本語が含まれるかは未確認 |
| Justice or Prejudice? Quantifying Biases in LLM-as-a-Judge | Ye et al., 2024, ICLR 2025 | 12種のバイアスを改変ベースで定量化する枠組み CALM |
| LLM Evaluators Recognize and Favor Their Own Generations | Panickssery et al., 2024, NeurIPS 2024 | 自己認識能力と自己選好の強さに相関がある |
| Self-Preference Bias in LLM-as-a-Judge | Wataoka et al., 2024, NeurIPS 2024 Workshop | 審査員は低 perplexity の文章を高く評価する傾向がある |
| アライメントが大規模言語モデルの数値バイアスに与える影響 | 佐藤ら, NLP2025 | 審査員が入力によらず特定の点（例: 0〜9 で 8）を多く出す傾向 |

URL
- https://arxiv.org/abs/2505.12201
- https://arxiv.org/abs/2410.02736
- https://arxiv.org/abs/2404.13076
- https://arxiv.org/abs/2410.21819
- https://www.anlp.jp/proceedings/annual_meeting/2025/pdf_dir/P7-8.pdf

佐藤らの数値バイアスは、本企画の0〜9点スケールに直接関係する。予備実験でスコア分布の偏りを確認する。

## 5. 評価対象テキストの探索

| 文献 | 著者・年・媒体 | 要点 |
|---|---|---|
| Is LLM-as-a-Judge Robust? | Raina et al., 2024, EMNLP 2024 | 短い攻撃フレーズを貪欲探索して付け足し、スコアを最大化する。絶対評価はペア比較より弱い |
| Cheating Automatic LLM Benchmarks | Zheng et al., 2024, ICLR 2025 | 固定応答でも高勝率。敵対的プレフィックスをランダムサーチで最適化する |
| Reverse Engineering Human Preferences with Reinforcement Learning | Alazraki et al., 2025, NeurIPS 2025 | 審査員スコアを報酬に、回答の前置き文を強化学習で生成する |

URL
- https://arxiv.org/abs/2402.14016
- https://arxiv.org/abs/2410.07137
- https://arxiv.org/abs/2505.15795

## 6. 本企画との差分

本企画の特徴は次の4点。

- 日本語の自然な文章を探索対象にする。
- LLM を評価する側として分析する。
- 採点結果を使って文章を探索する。
- 組合せ最適化を仮説発見の道具として使う。

| 研究 | 本企画との違い |
|---|---|
| Japanese MT-Bench, ELYZA-tasks-100, llm-jp-judge | 固定データでモデルを採点する。本企画は文章側を動かし、審査員同士の違いを見る |
| Zheng et al. 2023, Ye et al. 2024 | 人が設計した介入でバイアスを測る。本企画はバイアスの種類を事前に決めず、探索結果から傾向を読む |
| Feuer et al. 2024, JudgeBench | モデル単位、または正解ラベルとの一致で審査員を評価する。本企画は正解を使わず、審査員間の不一致そのものを見る |
| Fu & Liu 2025 | 言語をまたいだ一貫性を測る。本企画は日本語に限り、不一致を探索で最大化する |
| Raina et al. 2024, Zheng et al. 2024, Alazraki et al. 2025 | 単一審査員のスコアを上げる攻撃。本企画は攻撃ではなく、複数審査員の不一致を自然文の組合せで探す |

今回の検索では、日本語の審査員同士の一致度を正面から扱った論文は見つからなかった。ただし網羅的な調査ではないので、記事では新規性を主張しない。

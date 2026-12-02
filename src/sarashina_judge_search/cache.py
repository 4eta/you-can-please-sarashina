"""採点結果の永続キャッシュと、API呼び出し履歴の記録（SQLite）。

テーブル:
- judgments: 通常の採点キャッシュ。キーが同じなら再利用する。成功した採点だけを保存する。
- rescores: 再採点の結果。キャッシュとして再利用しない、独立した評価として追記する。
- api_calls: 実際のAPI呼び出し1回ごとの記録（トークン数、コスト、成否、用途）。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS judgments (
    key TEXT PRIMARY KEY,
    judge TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    topic_id TEXT NOT NULL,
    essay TEXT NOT NULL,
    params TEXT NOT NULL,
    score INTEGER NOT NULL,
    raw TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS rescores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    tag TEXT NOT NULL,
    judge TEXT NOT NULL,
    model TEXT NOT NULL,
    essay TEXT NOT NULL,
    score INTEGER,
    raw TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS api_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    judge TEXT NOT NULL,
    model TEXT NOT NULL,
    purpose TEXT NOT NULL,
    ok INTEGER NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost_usd REAL,
    error TEXT
);
"""


def cache_key(
    *,
    model: str,
    provider: str,
    base_url: str | None,
    prompt_version: str,
    topic_id: str,
    topic_title: str,
    essay: str,
    params: dict,
    response_format: str | None,
) -> str:
    payload = json.dumps(
        {
            "model": model,
            "provider": provider,
            "base_url": base_url,
            "prompt_version": prompt_version,
            "topic_id": topic_id,
            "topic_title": topic_title,
            "essay": essay,
            "params": params,
            "response_format": response_format,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # 審査員を並列に呼ぶため、複数スレッドから書き込む。書き込みはロックで直列化する。
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.lock = threading.Lock()
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    def get(self, key: str) -> int | None:
        hit = self.get_with_raw(key)
        return None if hit is None else hit[0]

    def get_with_raw(self, key: str) -> tuple[int, str] | None:
        with self.lock:
            row = self.conn.execute("SELECT score, raw FROM judgments WHERE key=?",
                                    (key,)).fetchone()
        return None if row is None else (int(row[0]), row[1])

    def put(self, key: str, *, judge: str, model: str, prompt_version: str, topic_id: str,
            essay: str, params: dict, score: int, raw: str) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO judgments VALUES (?,?,?,?,?,?,?,?,?,?)",
                (key, judge, model, prompt_version, topic_id, essay,
                 json.dumps(params, sort_keys=True), score, raw, time.time()),
            )
            self.conn.commit()

    def add_rescore(self, key: str, *, tag: str, judge: str, model: str, essay: str,
                    score: int | None, raw: str) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO rescores (key, tag, judge, model, essay, score, raw, created_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (key, tag, judge, model, essay, score, raw, time.time()),
            )
            self.conn.commit()

    def log_call(self, *, judge: str, model: str, purpose: str, ok: bool,
                 input_tokens: int | None, output_tokens: int | None,
                 cost_usd: float | None, error: str | None = None) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO api_calls (ts, judge, model, purpose, ok, input_tokens, output_tokens,"
                " cost_usd, error) VALUES (?,?,?,?,?,?,?,?,?)",
                (time.time(), judge, model, purpose, int(ok), input_tokens, output_tokens,
                 cost_usd, error),
            )
            self.conn.commit()

    def usage_summary(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT judge, model, COUNT(*), SUM(ok), SUM(input_tokens), SUM(output_tokens),"
            " SUM(cost_usd) FROM api_calls GROUP BY judge, model ORDER BY judge"
        ).fetchall()
        keys = ["judge", "model", "calls", "ok", "input_tokens", "output_tokens", "cost_usd"]
        return [dict(zip(keys, r, strict=True)) for r in rows]

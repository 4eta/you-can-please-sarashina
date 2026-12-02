"""文章ブロック候補の管理と、解ベクトルからのエッセイ組み立て。"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

Solution = tuple[int, ...]


@dataclass(frozen=True)
class Candidate:
    id: str
    text: str
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Block:
    name: str
    candidates: tuple[Candidate, ...]


@dataclass(frozen=True)
class Topic:
    id: str
    title: str
    claim: str


@dataclass
class BlockSet:
    """1つのお題に対する、ブロックごとの文章候補集合。"""

    topic: Topic
    blocks: list[Block]
    metadata: dict = field(default_factory=dict)
    joiner: str = ""

    @property
    def sizes(self) -> tuple[int, ...]:
        return tuple(len(b.candidates) for b in self.blocks)

    @property
    def space_size(self) -> int:
        n = 1
        for s in self.sizes:
            n *= s
        return n

    def assemble(self, x: Solution) -> str:
        if len(x) != len(self.blocks):
            raise ValueError(f"解の長さ {len(x)} がブロック数 {len(self.blocks)} と一致しない")
        parts = []
        for block, i in zip(self.blocks, x, strict=True):
            if not 0 <= i < len(block.candidates):
                raise ValueError(f"ブロック {block.name} の候補番号 {i} が範囲外")
            parts.append(block.candidates[i].text)
        return self.joiner.join(parts)

    def describe(self, x: Solution) -> list[dict]:
        return [
            {
                "block": b.name,
                "index": i,
                "id": b.candidates[i].id,
                "tags": list(b.candidates[i].tags),
            }
            for b, i in zip(self.blocks, x, strict=True)
        ]

    def random_solution(self, rng: random.Random) -> Solution:
        return tuple(rng.randrange(s) for s in self.sizes)

    def length_range(self) -> tuple[int, int]:
        """全組合せにおける文字数の最小値と最大値。"""
        lo = sum(min(len(c.text) for c in b.candidates) for b in self.blocks)
        hi = sum(max(len(c.text) for c in b.candidates) for b in self.blocks)
        j = len(self.joiner) * (len(self.blocks) - 1)
        return lo + j, hi + j


def load_topics(path: str | Path) -> dict[str, Topic]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {t["id"]: Topic(id=t["id"], title=t["title"], claim=t["claim"]) for t in data["topics"]}


def load_block_set(path: str | Path, topics: dict[str, Topic]) -> BlockSet:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    topic = topics[data["topic_id"]]
    blocks = [
        Block(
            name=b["name"],
            candidates=tuple(
                Candidate(id=c["id"], text=c["text"], tags=tuple(c.get("tags", [])))
                for c in b["candidates"]
            ),
        )
        for b in data["blocks"]
    ]
    return BlockSet(
        topic=topic,
        blocks=blocks,
        metadata=data.get("metadata", {}),
        joiner=data.get("joiner", ""),
    )

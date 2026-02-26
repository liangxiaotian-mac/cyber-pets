from __future__ import annotations

import hashlib
import math
import time
from collections import deque
from typing import Optional

from .models import MemoryItem


class MemorySystem:
    def __init__(self, short_term_limit: int = 10, embedding_dim: int = 32) -> None:
        self.short_term = deque(maxlen=short_term_limit)
        self.mid_term: list[MemoryItem] = []
        self.long_term: list[MemoryItem] = []
        self.embedding_dim = embedding_dim

    def add_dialogue(self, role: str, content: str) -> None:
        self.short_term.append((role, content))

    def add_memory(self, content: str, mem_type: str = "emotion", importance: float = 0.5) -> MemoryItem:
        vector = self.embed(content)
        item = MemoryItem(content=content, mem_type=mem_type, importance=importance, created_at=time.time(), vector=vector)
        self.mid_term.append(item)
        self.long_term.append(item)
        return item

    def retrieve(self, query: str, top_k: int = 3, min_score: float = 0.12) -> list[MemoryItem]:
        qv = self.embed(query)
        scored = [(self.cosine_similarity(qv, m.vector) * m.importance, m) for m in self.long_term]
        scored.sort(key=lambda x: x[0], reverse=True)
        filtered = [m for score, m in scored if score >= min_score]
        return filtered[:top_k]

    def apply_forgetting(self, decay_lambda: float = 0.01, now: Optional[float] = None) -> None:
        now = now or time.time()
        for mem in self.long_term:
            elapsed_hours = max(0.0, (now - mem.created_at) / 3600)
            mem.importance *= math.exp(-decay_lambda * elapsed_hours)

    def embed(self, text: str) -> list[float]:
        chunks = []
        for idx in range(self.embedding_dim):
            digest = hashlib.sha256(f"{idx}:{text}".encode("utf-8")).digest()
            chunks.append((int.from_bytes(digest[:4], "big") / 2**32) * 2 - 1)
        return chunks

    @staticmethod
    def cosine_similarity(v1: list[float], v2: list[float]) -> float:
        dot = sum(a * b for a, b in zip(v1, v2))
        norm1 = math.sqrt(sum(a * a for a in v1))
        norm2 = math.sqrt(sum(b * b for b in v2))
        if norm1 == 0 or norm2 == 0:
            return 0.0
        return dot / (norm1 * norm2)

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable


class EmotionState(str, Enum):
    HAPPY = "开心"
    CALM = "平静"
    BORED = "无聊"
    SAD = "难过"
    ANGRY = "生气"
    SLEEPY = "困"
    TSUNDERE = "傲娇"


@dataclass(slots=True)
class Personality:
    affection: int = 50
    extroversion: int = 50
    sensitivity: int = 50
    tsundere: int = 30
    care: int = 50
    independence: int = 50

    def apply_delta(self, **changes: int) -> None:
        for key, delta in changes.items():
            current = getattr(self, key)
            setattr(self, key, min(100, max(0, current + delta)))


@dataclass(slots=True)
class MemoryItem:
    content: str
    mem_type: str
    importance: float
    created_at: float
    vector: list[float] = field(default_factory=list)


@dataclass(slots=True)
class PetContext:
    weather: str = "clear"
    hour: int = 12
    interaction_score: float = 0.0
    ignored_hours: float = 0.0
    memory_mood_boost: float = 0.0


def average(values: Iterable[float]) -> float:
    vals = list(values)
    return sum(vals) / len(vals) if vals else 0.0

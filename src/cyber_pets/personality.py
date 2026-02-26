from __future__ import annotations

from dataclasses import dataclass, field

from .models import Personality


@dataclass(slots=True)
class PersonalityEngine:
    daily_cap: int = 6
    _applied_today: dict[str, int] = field(default_factory=dict)

    def evolve(self, personality: Personality, events: set[str]) -> Personality:
        deltas: dict[str, int] = {}

        if "owner_anxious" in events:
            deltas["care"] = deltas.get("care", 0) + 2
        if "long_ignored" in events:
            deltas["tsundere"] = deltas.get("tsundere", 0) + 3
        if "high_interaction" in events:
            deltas["affection"] = deltas.get("affection", 0) + 2
        if "owner_independent" in events:
            deltas["independence"] = deltas.get("independence", 0) + 1

        bounded = {
            key: self._bounded_delta(key, delta)
            for key, delta in deltas.items()
            if delta != 0
        }
        personality.apply_delta(**bounded)
        return personality

    def _bounded_delta(self, trait: str, delta: int) -> int:
        used = self._applied_today.get(trait, 0)
        remaining = max(0, self.daily_cap - used)
        allowed = min(delta, remaining)
        self._applied_today[trait] = used + allowed
        return allowed

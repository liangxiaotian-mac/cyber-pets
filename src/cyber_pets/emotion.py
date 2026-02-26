from __future__ import annotations

from dataclasses import dataclass

from .models import EmotionState, PetContext


@dataclass(slots=True)
class EmotionEngine:
    recalc_interval_minutes: int = 30

    def recalculate(self, context: PetContext) -> tuple[EmotionState, dict[EmotionState, float]]:
        weights = {
            EmotionState.HAPPY: 40.0,
            EmotionState.CALM: 35.0,
            EmotionState.BORED: 20.0,
            EmotionState.SAD: 10.0,
            EmotionState.ANGRY: 5.0,
            EmotionState.SLEEPY: 5.0,
            EmotionState.TSUNDERE: 10.0,
        }

        if context.weather.lower() in {"rain", "rainy"}:
            weights[EmotionState.SAD] += 10
        if context.weather.lower() in {"sun", "sunny", "clear"}:
            weights[EmotionState.HAPPY] += 10

        if context.hour < 7 or context.hour >= 22:
            weights[EmotionState.SLEEPY] += 15

        weights[EmotionState.HAPPY] += max(0.0, context.interaction_score * 8)
        weights[EmotionState.CALM] += max(0.0, context.interaction_score * 3)

        weights[EmotionState.BORED] += max(0.0, context.ignored_hours * 1.8)
        weights[EmotionState.SAD] += max(0.0, context.ignored_hours * 1.2)

        weights[EmotionState.HAPPY] += context.memory_mood_boost
        weights[EmotionState.CALM] += context.memory_mood_boost / 2

        state = max(weights, key=weights.get)
        return state, weights

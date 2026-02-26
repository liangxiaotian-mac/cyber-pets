from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .emotion import EmotionEngine
from .memory import MemorySystem
from .models import EmotionState, PetContext, Personality
from .personality import PersonalityEngine
from .storage import SQLiteStore


@dataclass(slots=True)
class CyberPet:
    db_path: str = "cyber_pets.db"
    schema_path: str = str(Path(__file__).resolve().parents[2] / "db" / "schema.sql")
    emotion_engine: EmotionEngine = field(default_factory=EmotionEngine)
    personality_engine: PersonalityEngine = field(default_factory=PersonalityEngine)
    memory_system: MemorySystem = field(default_factory=MemorySystem)

    def __post_init__(self) -> None:
        self.store = SQLiteStore(self.db_path, self.schema_path)
        self.store.initialize()
        self.personality: Personality = self.store.load_personality()
        self.current_emotion: EmotionState = EmotionState.CALM

    def interact(self, user_text: str, context: PetContext) -> str:
        self.store.save_message("user", user_text)
        self.memory_system.add_dialogue("user", user_text)
        memories = self.memory_system.retrieve(user_text, top_k=3)

        events = set()
        if context.interaction_score >= 1.0:
            events.add("high_interaction")
        if context.ignored_hours > 12:
            events.add("long_ignored")
        if "压力" in user_text or "焦虑" in user_text:
            events.add("owner_anxious")

        self.personality = self.personality_engine.evolve(self.personality, events)
        self.store.save_personality(self.personality)

        context.memory_mood_boost = min(8.0, sum(m.importance for m in memories) * 2)
        state, weights = self.emotion_engine.recalculate(context)
        self.current_emotion = state
        converted = {k.value: v for k, v in weights.items()}
        self.store.save_emotion(state.value, converted, reason=",".join(sorted(events)))

        reply = self._compose_reply(user_text, memories)
        self.store.save_message("pet", reply)
        self.memory_system.add_dialogue("pet", reply)
        self.memory_system.add_memory(user_text, mem_type="dialogue", importance=0.6)
        return reply

    def _compose_reply(self, user_text: str, memories: list) -> str:
        memory_hint = f"我记得你提过：{memories[0].content}。" if memories else ""
        caring = "要不要先休息一下，我会陪着你。" if self.personality.care >= 55 else "我在这儿。"
        tsundere_style = "哼，虽然我有点嘴硬，但还是很在意你。" if self.personality.tsundere >= 50 else ""
        return f"[{self.current_emotion.value}] {memory_hint}{caring}{tsundere_style} 你刚刚说的是：{user_text}"

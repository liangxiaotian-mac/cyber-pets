import unittest

from cyber_pets.emotion import EmotionEngine
from cyber_pets.memory import MemorySystem
from cyber_pets.models import EmotionState, PetContext, Personality
from cyber_pets.personality import PersonalityEngine


class CoreTests(unittest.TestCase):
    def test_emotion_engine_prefers_sleepy_at_night(self):
        engine = EmotionEngine()
        state, _ = engine.recalculate(PetContext(hour=23, weather="rain", ignored_hours=20))
        self.assertIn(state, {EmotionState.SLEEPY, EmotionState.BORED, EmotionState.SAD})

    def test_personality_engine_daily_cap(self):
        engine = PersonalityEngine(daily_cap=2)
        p = Personality()
        engine.evolve(p, {"high_interaction"})
        engine.evolve(p, {"high_interaction"})
        self.assertEqual(p.affection, 52)

    def test_memory_retrieve_top_k(self):
        memory = MemorySystem()
        memory.add_memory("主人最近压力大", importance=1.0)
        memory.add_memory("今天阳光很好", importance=0.2)
        result = memory.retrieve("压力", top_k=1)
        self.assertEqual(len(result), 1)


if __name__ == "__main__":
    unittest.main()

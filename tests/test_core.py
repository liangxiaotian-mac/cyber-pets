import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from http.client import IncompleteRead

from cyber_pets.emotion import EmotionEngine
from cyber_pets.cli import _build_context as build_cli_context
from cyber_pets.memory import MemorySystem
from cyber_pets.models import EmotionState, PetContext, Personality
from cyber_pets.ollama_bootstrap import ensure_ollama_ready
from cyber_pets.pet import CyberPet
from cyber_pets.personality import PersonalityEngine
from cyber_pets.system_actions import SystemActions


class CoreTests(unittest.TestCase):
    def test_cli_context_should_lower_interaction_on_negative_text(self):
        context = build_cli_context("不必了，你走吧，我现在很烦躁", 15)
        self.assertLessEqual(context.interaction_score, 0.18)

    def test_emotion_engine_should_not_stay_happy_on_strong_negative_context(self):
        engine = EmotionEngine()
        state, _ = engine.recalculate(PetContext(hour=15, interaction_score=0.05, weather="neutral"))
        self.assertNotEqual(state, EmotionState.HAPPY)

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

    def test_pet_reply_handles_anxiety_with_actionable_question(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"))
            reply = pet.interact(
                "我最近很焦虑，压力特别大",
                PetContext(hour=10, interaction_score=1.0),
            )
        self.assertIn("最担心", reply)
        self.assertIn("第一步", reply)

    def test_pet_reply_can_continue_context(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"))
            pet.interact("我明天要面试", PetContext(hour=9, interaction_score=1.0))
            reply = pet.interact("现在还是有点紧张", PetContext(hour=10, interaction_score=1.0))
        self.assertIn("最担心", reply)

    def test_ollama_bootstrap_requires_model(self):
        ok, reason = ensure_ollama_ready(model="", auto_install=False, auto_pull=False)
        self.assertFalse(ok)
        self.assertEqual(reason, "missing model")

    def test_clean_llm_reply_rejects_non_pet_phrases(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"))
            blocked = pet._clean_llm_reply("已读。作为AI我无法处理这个请求。", "你在吗")
        self.assertIsNone(blocked)

    def test_clean_llm_reply_rejects_emoji_and_english_slang(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"))
            blocked = pet._clean_llm_reply("wanna try some 甜点吗？☀️", "你在吗")
        self.assertIsNone(blocked)

    def test_clean_llm_reply_rejects_irrelevant_topic(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"))
            blocked = pet._clean_llm_reply("我们一起看彩虹吧。", "我今天工作好累")
        self.assertIsNone(blocked)

    def test_clean_llm_reply_rejects_pet_name_as_user_address(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"))
            pet.pet_name = "小Q"
            blocked = pet._clean_llm_reply("你真会说话，小Q。", "你回来啦？")
        self.assertIsNone(blocked)

    def test_clean_llm_reply_rejects_pet_name_case_variant_as_user_address(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"))
            pet.pet_name = "小Q"
            blocked = pet._clean_llm_reply("下午好啊，小q，有你在我就安心。", "下午好啊，小q")
        self.assertIsNone(blocked)

    def test_local_reply_keeps_pet_identity_tone(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            reply = pet.interact("今天有点难受", PetContext(hour=10, interaction_score=1.0))
        self.assertIn(pet.pet_name, reply)

    def test_system_actions_parse_create_folder(self):
        actions = SystemActions()
        parsed = actions.parse("帮我在桌面创建文件夹 工作资料")
        self.assertIsNotNone(parsed)
        action, args = parsed
        self.assertEqual(action, "create_folder")
        self.assertEqual(args["name"], "工作资料")

    def test_system_actions_parse_write_note(self):
        actions = SystemActions()
        parsed = actions.parse("来，帮我创建一个文件在桌面上，写个日记")
        self.assertIsNotNone(parsed)
        action, _ = parsed
        self.assertEqual(action, "write_note")

    def test_system_actions_parse_weather_query(self):
        actions = SystemActions()
        parsed = actions.parse("帮我查一下今天的天气")
        self.assertIsNotNone(parsed)
        action, _ = parsed
        self.assertEqual(action, "weather_query")

    def test_system_actions_ignore_status_question(self):
        actions = SystemActions()
        parsed = actions.parse("日记写好了？在哪呢？")
        self.assertIsNone(parsed)

    def test_system_actions_default_diary_content(self):
        content = SystemActions._default_diary_content()
        self.assertIn("今日小日记", content)

    def test_system_actions_today_diary_title(self):
        title = SystemActions._today_diary_title()
        self.assertIn(datetime.now().strftime("%Y-%m-%d"), title)

    def test_system_actions_parse_site_short_followup(self):
        actions = SystemActions()
        parsed = actions.parse("那百度呢？")
        self.assertIsNotNone(parsed)
        action, args = parsed
        self.assertEqual(action, "open_url")
        self.assertEqual(args["url"], "https://www.baidu.com")

    def test_system_actions_parse_google_search_query(self):
        actions = SystemActions()
        parsed = actions.parse("打开谷歌浏览器，访问google，查一下今天的天气")
        self.assertIsNotNone(parsed)
        action, args = parsed
        self.assertEqual(action, "open_url")
        self.assertIn("google.com/search?q=", args["url"])

    def test_system_actions_parse_browser_self_weather_query(self):
        actions = SystemActions()
        parsed = actions.parse("好吧，那你帮我开浏览器我自己查天气吧")
        self.assertIsNotNone(parsed)
        action, args = parsed
        self.assertEqual(action, "open_url")
        self.assertIn("google.com/search?q=", args["url"])

    def test_system_actions_parse_lookup_place(self):
        actions = SystemActions()
        parsed = actions.parse("Takehiracho是哪里？")
        self.assertIsNotNone(parsed)
        action, args = parsed
        self.assertEqual(action, "lookup_place")
        self.assertEqual(args["query"], "Takehiracho")

    def test_system_actions_parse_basic_time_question(self):
        actions = SystemActions()
        parsed = actions.parse("现在几点")
        self.assertIsNotNone(parsed)
        action, _ = parsed
        self.assertEqual(action, "get_time")

    def test_system_actions_parse_clear_memory(self):
        actions = SystemActions()
        parsed = actions.parse("帮我清除记忆")
        self.assertIsNotNone(parsed)
        action, _ = parsed
        self.assertEqual(action, "clear_memory")

    def test_system_actions_parse_knowledge_query(self):
        actions = SystemActions()
        parsed = actions.parse("帮我查查乔布斯是谁")
        self.assertIsNotNone(parsed)
        action, args = parsed
        self.assertEqual(action, "knowledge_query")
        self.assertIn("乔布斯", args["query"])

    def test_system_actions_parse_knowledge_query_know_pattern(self):
        actions = SystemActions()
        parsed = actions.parse("你知道比尔盖茨吗？")
        self.assertIsNotNone(parsed)
        action, args = parsed
        self.assertEqual(action, "knowledge_query")
        self.assertIn("比尔盖茨", args["query"])

    def test_system_actions_parse_knowledge_query_tell_pattern(self):
        actions = SystemActions()
        parsed = actions.parse("说说马斯克")
        self.assertIsNotNone(parsed)
        action, args = parsed
        self.assertEqual(action, "knowledge_query")
        self.assertIn("马斯克", args["query"])

    def test_system_actions_parse_remind_me_as_todo(self):
        actions = SystemActions()
        parsed = actions.parse("提醒我明天买彩票")
        self.assertIsNotNone(parsed)
        action, args = parsed
        self.assertEqual(action, "add_todo")
        self.assertIn("明天", args["content"])
        self.assertIn("买彩票", args["content"])

    def test_pet_can_rename_and_persist_name(self):
        with TemporaryDirectory() as tmpdir:
            db = str(Path(tmpdir) / "pet.db")
            pet = CyberPet(db_path=db, ollama_model="")
            pet.interact("那今天开始你叫小Q", PetContext(hour=10, interaction_score=1.0))
            self.assertEqual(pet.pet_name, "小Q")
            pet2 = CyberPet(db_path=db, ollama_model="")
            self.assertEqual(pet2.pet_name, "小Q")

    def test_pet_should_correct_wrong_called_name(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            pet.pet_name = "小赛博"
            reply = pet.interact("下午好啊，小q", PetContext(hour=15, interaction_score=0.8))
        self.assertIn("名字是“小赛博”", reply)
        self.assertIn("那今天开始你叫", reply)

    def test_name_query_should_answer_not_rename(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            original = pet.pet_name
            reply = pet.interact("你还记得你叫什么名字吗？", PetContext(hour=15, interaction_score=0.8))
        self.assertIn("我现在叫", reply)
        self.assertEqual(pet.pet_name, original)

    def test_rename_command_still_works(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            pet.interact("那今天开始你叫小Q", PetContext(hour=15, interaction_score=0.8))
        self.assertEqual(pet.pet_name, "小Q")

    def test_invalid_loaded_pet_name_should_be_sanitized(self):
        with TemporaryDirectory() as tmpdir:
            db = str(Path(tmpdir) / "pet.db")
            pet = CyberPet(db_path=db, ollama_model="")
            pet.store.save_pet_name("什么名字吗")
            pet2 = CyberPet(db_path=db, ollama_model="")
        self.assertEqual(pet2.pet_name, "小赛博")

    def test_pet_status_smalltalk_should_not_use_reasoning_template(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            reply = pet.interact("你回来啦？今天去哪里玩了？", PetContext(hour=10, interaction_score=1.0))
        self.assertNotIn("分步骤推演", reply)
        self.assertNotIn("确认目标", reply)

    def test_pure_greeting_should_be_short_and_not_rigid(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            reply = pet.interact("下午好啊", PetContext(hour=15, interaction_score=0.8))
        self.assertNotIn("轻重顺序", reply)
        self.assertNotIn("之前提到过", reply)

    def test_direct_conclusion_mode_should_not_ask_back(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            reply = pet.interact("你能想好了告诉我么，请给我结论", PetContext(hour=15, interaction_score=0.8))
        self.assertIn("结论", reply)
        self.assertNotIn("？", reply)

    def test_non_greeting_should_not_force_afternoon_greeting(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            reply = pet.interact("最近迷上了f1电影", PetContext(hour=15, interaction_score=0.8))
        self.assertNotIn("下午好", reply)

    def test_pet_clear_memory(self):
        with TemporaryDirectory() as tmpdir:
            db = str(Path(tmpdir) / "pet.db")
            pet = CyberPet(db_path=db, ollama_model="")
            pet.interact("那今天开始你叫小Q", PetContext(hour=10, interaction_score=1.0))
            pet.interact("我明天开会", PetContext(hour=10, interaction_score=1.0))
            self.assertGreater(len(pet.memory_system.short_term), 0)
            pet.clear_memory()
            self.assertEqual(len(pet.memory_system.short_term), 0)
            self.assertEqual(pet.pet_name, "小赛博")

            pet2 = CyberPet(db_path=db, ollama_model="")
            self.assertEqual(pet2.pet_name, "小赛博")

    def test_pet_lookup_local_knowledge(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            pet.interact("乔布斯是苹果公司的联合创始人", PetContext(hour=10, interaction_score=1.0))
            found = pet.lookup_local_knowledge("乔布斯")
        self.assertIsNotNone(found)

    def test_pet_can_learn_knowledge(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            pet.learn_knowledge("马斯克", "马斯克是特斯拉与SpaceX相关人物。")
            found = pet.lookup_local_knowledge("马斯克")
        self.assertIsNotNone(found)

    def test_lookup_local_knowledge_should_not_return_unrelated_smalltalk(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            pet.interact("哦豁～下午好啊", PetContext(hour=15, interaction_score=0.8))
            pet.interact("你了解f1？", PetContext(hour=15, interaction_score=0.8))
            found = pet.lookup_local_knowledge("擎天柱")
        self.assertIsNone(found)

    def test_informative_filter_should_ignore_short_greeting(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            self.assertFalse(pet._is_informative_text("下午好啊，宝贝"))

    def test_startup_greeting_should_include_emotion_and_question(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            msg = pet.startup_greeting(15)
        self.assertIn("[", msg)
        self.assertIn("]", msg)
        self.assertIn("？", msg)

    def test_identity_query_should_answer_directly(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            reply = pet.interact("你是谁", PetContext(hour=15, interaction_score=0.8))
        self.assertIn("我是你的桌宠", reply)
        self.assertIn(pet.pet_name, reply)

    def test_sing_capability_query_should_be_direct(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            reply = pet.interact("你会唱什么歌", PetContext(hour=15, interaction_score=0.8))
        self.assertIn("我会哼", reply)
        self.assertIn("点歌名", reply)

    def test_song_request_should_return_humming(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            reply = pet.interact("来一段《稻香》", PetContext(hour=15, interaction_score=0.8))
        self.assertIn("《稻香》", reply)
        self.assertIn("♪", reply)

    def test_can_switch_to_bilingual_mode_and_persist(self):
        with TemporaryDirectory() as tmpdir:
            db = str(Path(tmpdir) / "pet.db")
            pet = CyberPet(db_path=db, ollama_model="")
            reply = pet.interact("以后用中英混合跟我说话", PetContext(hour=15, interaction_score=0.8))
            self.assertEqual(pet.language_mode, "mix")
            self.assertIn("中英混合模式", reply)
            pet2 = CyberPet(db_path=db, ollama_model="")
            self.assertEqual(pet2.language_mode, "mix")

    def test_bilingual_mode_local_reply_should_include_english_tail(self):
        with TemporaryDirectory() as tmpdir:
            pet = CyberPet(db_path=str(Path(tmpdir) / "pet.db"), ollama_model="")
            pet.interact("切换中英混合模式", PetContext(hour=15, interaction_score=0.8))
            reply = pet.interact("你是谁", PetContext(hour=15, interaction_score=0.8))
        self.assertTrue(any(k in reply.lower() for k in ("i'm here for you", "step by step", "let's keep going", "we got this")))

    def test_lookup_google_summary_should_not_crash_on_incomplete_read(self):
        actions = SystemActions()
        with patch("cyber_pets.system_actions.request.urlopen", side_effect=IncompleteRead(b"partial")):
            with patch.object(actions, "open_url", return_value=None):
                result = actions.lookup_google_summary("秦始皇")
        self.assertTrue(result.ok)
        self.assertIn("已帮你打开浏览器搜索", result.message)


if __name__ == "__main__":
    unittest.main()

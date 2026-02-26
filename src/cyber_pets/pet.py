from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import List, Optional, Set
from urllib import error, request

from .emotion import EmotionEngine
from .memory import MemorySystem
from .models import EmotionState, MemoryItem, PetContext, Personality
from .personality import PersonalityEngine
from .storage import SQLiteStore


@dataclass
class CyberPet:
    db_path: str = "cyber_pets.db"
    schema_path: str = str(Path(__file__).resolve().parents[2] / "db" / "schema.sql")
    emotion_engine: EmotionEngine = field(default_factory=EmotionEngine)
    personality_engine: PersonalityEngine = field(default_factory=PersonalityEngine)
    memory_system: MemorySystem = field(default_factory=MemorySystem)
    ollama_model: str = field(default_factory=lambda: os.environ.get("CYBER_PETS_OLLAMA_MODEL", "qwen2.5:3b").strip())
    ollama_base_url: str = field(default_factory=lambda: os.environ.get("CYBER_PETS_OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/"))
    ollama_timeout_sec: int = field(default_factory=lambda: int(os.environ.get("CYBER_PETS_OLLAMA_TIMEOUT", "30")))

    def __post_init__(self) -> None:
        self.store = SQLiteStore(self.db_path, self.schema_path)
        self.store.initialize()
        self.personality: Personality = self.store.load_personality()
        loaded_name = self.store.load_pet_name()
        self.pet_name = self._sanitize_pet_name(loaded_name)
        if self.pet_name != loaded_name:
            self.store.save_pet_name(self.pet_name)
        self.language_mode = self._sanitize_language_mode(self.store.load_setting("language_mode", "zh"))
        if self.language_mode != self.store.load_setting("language_mode", "zh"):
            self.store.save_setting("language_mode", self.language_mode)
        self.current_emotion: EmotionState = EmotionState.CALM
        self._last_startup_message: str = ""
        self._hydrate_memory_from_store()

    def interact(self, user_text: str, context: PetContext) -> str:
        self.store.save_message("user", user_text)
        self.memory_system.add_dialogue("user", user_text)
        renamed = self._extract_new_name(user_text)
        if renamed:
            self.pet_name = renamed
            self.store.save_pet_name(renamed)

        memories = self.memory_system.retrieve(user_text, top_k=3, min_score=0.12)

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
        if self._is_informative_text(user_text):
            self.memory_system.add_memory(user_text, mem_type="dialogue", importance=0.6)
        return reply

    def clear_memory(self) -> None:
        self.store.clear_memory_records()
        self.memory_system = MemorySystem()
        self.pet_name = "小赛博"
        self.store.save_pet_name(self.pet_name)
        self.language_mode = "zh"
        self.store.save_setting("language_mode", self.language_mode)

    def learn_knowledge(self, query: str, answer: str) -> None:
        text = f"{query}：{answer}".strip()
        if len(query.strip()) >= 2 and self._is_informative_text(answer):
            self.memory_system.add_memory(text, mem_type="knowledge", importance=0.85)

    def startup_greeting(self, hour: int) -> str:
        context = PetContext(weather="clear", hour=hour, interaction_score=0.2, ignored_hours=0.0)
        state, _ = self.emotion_engine.recalculate(context)
        self.current_emotion = state
        now_salt = datetime.now().isoformat(timespec="seconds")

        if hour < 11:
            time_line = self._pick_dynamic(
                ["早上好呀。", "早安，我已经精神满满了。", "早呀，我刚刚完成晨间巡逻。", "新的一天到站啦，我先来报个到。"],
                f"startup:morning:time:{now_salt}",
            )
            question = self._pick_dynamic(
                ["今天你最想先完成哪件小事？", "要不要先定一个轻量目标，我陪你开始？", "今天第一件要紧事是什么？我可以先帮你开个头。"],
                f"startup:morning:q:{now_salt}",
            )
        elif hour < 14:
            time_line = self._pick_dynamic(
                ["中午好，我来陪你缓一口气。", "中午好呀，记得补点能量。", "午间模式已开启，我来给你递个台阶休息一下。", "中午到啦，我先陪你把节奏放慢一点。"],
                f"startup:noon:time:{now_salt}",
            )
            question = self._pick_dynamic(
                ["下午开始前，你最想先推进哪一件？", "要不要先聊聊你上午最有成就感的事？", "午休后你最想优先处理哪一块？"],
                f"startup:noon:q:{now_salt}",
            )
        elif hour < 18:
            time_line = self._pick_dynamic(
                [
                    "下午好，我一直在这儿等你。",
                    "下午好，看到你我状态就亮了。",
                    "下午这会儿刚刚好，我已经把陪聊模式调好了。",
                    "下午好呀，你一出现我就进入工作搭子状态了。",
                    "欢迎回来，下午场我已经就位。",
                ],
                f"startup:afternoon:time:{now_salt}",
            )
            question = self._pick_dynamic(
                [
                    "这会儿你是想放松一下，还是继续冲刺？",
                    "下午后半段你最想我陪你处理什么？",
                    "现在最卡你的那件事，要不要我陪你一起拆掉？",
                    "要不要先清一件小任务，找回一点节奏感？",
                ],
                f"startup:afternoon:q:{now_salt}",
            )
        else:
            time_line = self._pick_dynamic(
                ["晚上好，今天辛苦啦。", "晚上好，我在这儿接住你。", "夜间模式上线，我先陪你把心情放下来。", "晚上好，今天这一路你已经很不容易了。"],
                f"startup:night:time:{now_salt}",
            )
            question = self._pick_dynamic(
                ["今晚你想复盘一下今天，还是先放松？", "睡前要不要让我陪你整理下明天待办？", "今晚要先充电休息，还是先收个尾？"],
                f"startup:night:q:{now_salt}",
            )

        mood_line = {
            EmotionState.HAPPY: "我今天心情很亮。",
            EmotionState.CALM: "我现在状态很稳。",
            EmotionState.BORED: "你一来我立刻不无聊了。",
            EmotionState.SAD: "我有点低落，但见到你就好多了。",
            EmotionState.ANGRY: "我有一点烦躁，不过已经收好了。",
            EmotionState.SLEEPY: "我有点困，但会认真陪你。",
            EmotionState.TSUNDERE: "哼，我只是刚好在这儿等你。",
        }.get(state, "我在这儿。")

        message = f"[{state.value}] {self.pet_name}来打招呼啦，{time_line} {mood_line} {question}"
        if message == self._last_startup_message and hour >= 14:
            alt_q = self._pick_dynamic(
                ["我在呢，你想先聊两句，还是让我帮你做件小事？", "你先说一个目标，我来帮你把第一步变简单。"],
                f"startup:fallback:{now_salt}",
            )
            message = f"[{state.value}] {self.pet_name}来打招呼啦，{time_line} {mood_line} {alt_q}"
        self._last_startup_message = message
        return message

    def lookup_local_knowledge(self, query: str, top_k: int = 2) -> Optional[str]:
        memories = self.memory_system.retrieve(query, top_k=top_k, min_score=0.1)
        q = self._canonical_text(query)
        strict_hits = [m for m in memories if self._memory_matches_query(m.content, q)]
        if strict_hits:
            memories = strict_hits
        else:
            memories = []
            for mem in reversed(self.memory_system.long_term):
                if self._memory_matches_query(mem.content, q):
                    memories.append(mem)
                    break
        picked: List[str] = []
        for mem in memories:
            content = unescape(mem.content.strip())
            if not self._is_informative_text(content):
                continue
            if content in picked:
                continue
            picked.append(content)
            if len(picked) >= top_k:
                break
        if not picked:
            return None
        if len(picked) == 1:
            return f"我在本地记忆里找到这条相关信息：{picked[0]}"
        return "我在本地记忆里找到了这些相关信息：" + "；".join(picked)

    def _compose_reply(self, user_text: str, memories: List[MemoryItem]) -> str:
        correction = self._name_correction_reply(user_text)
        if correction:
            return f"[{self.current_emotion.value}] {correction}"

        llm_reply = self._try_ollama_reply(user_text, memories)
        if llm_reply:
            text = self._post_process_reply(user_text, llm_reply)
            return f"[{self.current_emotion.value}] {text}"
        local = self._compose_local_reply(user_text, memories)
        text = self._post_process_reply(user_text, local)
        return f"[{self.current_emotion.value}] {text}"

    def _try_ollama_reply(self, user_text: str, memories: List[MemoryItem]) -> Optional[str]:
        if not self.ollama_model:
            return None

        memory_lines = [f"- {m.content}" for m in memories[:2] if m.content != user_text]
        if not memory_lines:
            memory_lines = ["- 暂无可用相关记忆"]

        recent_msgs = self._recent_user_messages(limit=3)
        recent_lines = [f"- {m}" for m in recent_msgs] if recent_msgs else ["- 暂无历史对话"]
        prompt = (
            f"你是用户的桌面宠物，名字叫'{self.pet_name}'。\n"
            "你的核心身份规则（必须遵守）：\n"
            "1) 你是宠物陪伴者，不是客服，不是助手，不是系统，不是工具。\n"
            "2) 禁止出现'已读''收到''作为AI''语言模型''我无法'这类客服或模型自述口吻。\n"
            "3) 不要教训用户，不要下结论贴标签。\n"
            "4) 语气要像宠物：有情绪、会陪伴、会轻微撒娇，但不幼稚。\n"
            f"5) {self._reply_language_instruction(user_text)}，2-4句。\n"
            "6) 不要使用 emoji，不要夹杂英文口头禅。\n"
            "\n"
            "回复结构（必须）：\n"
            "A. 先接住情绪（1句）\n"
            "B. 给一个非常具体的小建议（1句）\n"
            "C. 以开放问题收尾（1句）\n"
            "\n"
            "要求：\n"
            "1) 避免复述用户原话。\n"
            "2) 结合当前情绪与人格参数，但不要机械地念参数。\n"
            "3) 不要输出任何解释、标签、思维过程。\n"
            "4) 把用户称为'你'，把自己称为'我'。\n"
            "\n"
            f"当前宠物情绪：{self.current_emotion.value}\n"
            f"人格: care={self.personality.care}, tsundere={self.personality.tsundere}, affection={self.personality.affection}, independence={self.personality.independence}\n"
            "相关记忆:\n"
            + "\n".join(memory_lines)
            + "\n最近用户消息:\n"
            + "\n".join(recent_lines)
            + f"\n用户刚刚说：{user_text}\n"
            "请直接输出回复内容："
        )

        try:
            payload = {
                "model": self.ollama_model,
                "prompt": prompt,
                "stream": False,
            }
            req = request.Request(
                url=f"{self.ollama_base_url}/api/generate",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(req, timeout=self.ollama_timeout_sec) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except (error.URLError, error.HTTPError, TimeoutError, ValueError, OSError):
            return None

        response = self._clean_llm_reply(str(body.get("response", "")), user_text)
        if not response:
            return None
        return response

    def _compose_local_reply(self, user_text: str, memories: List[MemoryItem]) -> str:
        language_mode = self._extract_language_mode(user_text)
        if language_mode:
            self.language_mode = language_mode
            self.store.save_setting("language_mode", language_mode)
            if language_mode == "mix":
                return "好的，已切到中英混合模式。后面我会以中文为主，适当夹一点英文。"
            return "好的，已切回纯中文模式。"
        if self._is_identity_query(user_text):
            return self._identity_answer()
        if self._is_sing_request(user_text):
            return self._sing_reply(user_text)
        if self._is_name_query(user_text):
            return self._name_answer()
        intents = self._detect_intents(user_text)
        if self._wants_direct_conclusion(user_text):
            return self._conclusion_reply(user_text, memories)
        if "pet_status_chat" in intents:
            return self._pet_status_smalltalk_reply(user_text, memories)
        if self._is_pure_greeting(intents):
            return self._greeting_reply()

        opening = self._pet_identity_opening()
        mood_opening = self._opening_by_emotion()
        empathy = self._empathy_line(intents)
        memory_hint = self._memory_hint(user_text, memories)
        suggestion = self._suggestion_line(intents)
        follow_up = self._follow_up_question(intents)
        style = self._style_line()

        segments = [opening, mood_opening, empathy, memory_hint, suggestion, style, follow_up]
        return " ".join(s for s in segments if s).strip()

    def _name_answer(self) -> str:
        return f"我记得呀，我现在叫“{self.pet_name}”。如果你想改名，直接说“那今天开始你叫XXX”。"

    def _identity_answer(self) -> str:
        if self.language_mode == "mix":
            return f"我是你的桌宠“{self.pet_name}”，会陪你聊天、查信息、记待办，也会哼歌给你听。I'm here for you."
        return f"我是你的桌宠“{self.pet_name}”，会陪你聊天、查信息、记待办，也会哼歌给你听。"

    def _sing_reply(self, user_text: str) -> str:
        title = self._extract_song_title(user_text)
        if "会唱什么歌" in user_text or "能唱什么" in user_text:
            return "我会哼流行、轻音乐和动漫向旋律。你点歌名，我先给你哼两句。"
        if title:
            return f"收到，给你来一段《{title}》的氛围哼唱：♪ 啦～啦啦啦，哒啦哒啦～ ♪ 嗯哼～嗯哼哼，啦啦～"
        return "好呀，我先哼两句给你：♪ 啦～啦啦啦，哒啦哒啦～ ♪ 嗯哼～嗯哼哼，啦啦～ 你想点哪首？"

    def _conclusion_reply(self, user_text: str, memories: List[MemoryItem]) -> str:
        memory_hint = self._memory_hint(user_text, memories)
        core = self._pick(
            [
                "结论：你现在需要的是一个直接可执行的小方案。",
                "结论：先抓住最关键的一步，不用一次解决全部问题。",
            ]
        )
        action = self._pick(
            [
                "先用 10 分钟把目标写成一句话，再列 3 个下一步动作，按顺序做第一件。",
                "先确认你最在意的结果，再把今天能完成的一步立刻做掉。",
            ]
        )
        parts = [core, memory_hint, action]
        return " ".join(p for p in parts if p)

    def _greeting_reply(self) -> str:
        hour = datetime.now().hour
        if hour < 11:
            time_word = "早上好"
        elif hour < 14:
            time_word = "中午好"
        elif hour < 18:
            time_word = "下午好"
        else:
            time_word = "晚上好"
        opening = self._pick(
            [
                f"{self.pet_name}在呢，{time_word}呀。",
                f"嗨，我在这儿，{time_word}。",
                f"{time_word}，我这边已经开机等你了。",
            ]
        )
        follow = self._pick(
            [
                "今天想先聊聊近况，还是让我陪你做点小事？",
                "你现在想放松一下，还是继续推进手头的事？",
            ]
        )
        return f"{opening} {follow}"

    def _pet_status_smalltalk_reply(self, user_text: str, memories: List[MemoryItem]) -> str:
        opening = self._pet_identity_opening()
        mood = self._opening_by_emotion()
        playful = self._pick(
            [
                "今天我大部分时间都在桌面巡逻，顺便等你回来。",
                "我刚刚在桌面发呆充电，看到你我就精神了。",
            ]
        )
        memory_hint = self._memory_hint(user_text, memories)
        follow = "你今天最想让我陪你做点什么？"
        segments = [opening, mood, playful, memory_hint, follow]
        return " ".join(s for s in segments if s).strip()

    def _pet_identity_opening(self) -> str:
        return self._pick(
            [
                f"我这只桌宠{self.pet_name}在这儿，先把你接住。",
                f"{self.pet_name}已上线，先陪你稳一稳。",
            ]
        )

    def _recent_user_messages(self, limit: int = 3) -> List[str]:
        results: List[str] = []
        for role, content in reversed(self.memory_system.short_term):
            if role == "user" and content not in results:
                results.append(content)
            if len(results) >= limit:
                break
        return list(reversed(results))

    def _opening_by_emotion(self) -> str:
        options = {
            EmotionState.HAPPY: ["见到你我状态一下就亮了。", "你来得正好，我很想和你聊聊。"],
            EmotionState.CALM: ["我在，慢慢说就好。", "我们一步一步来，我会认真听。"],
            EmotionState.BORED: ["你终于来了，我精神好多了。", "现在有你在，空气都热闹一点。"],
            EmotionState.SAD: ["我有点低落，但还是想好好陪你。", "今天情绪偏沉，不过你说的话我都在听。"],
            EmotionState.ANGRY: ["我先把情绪放一边，专心听你。", "我有点烦躁，但不会把它丢给你。"],
            EmotionState.SLEEPY: ["我有点困，但你开口我就清醒了。", "虽然犯困，我还是想把你接住。"],
            EmotionState.TSUNDERE: ["哼，我可不是专门等你，只是刚好在。", "你别多想，我只是顺手关心一下你。"],
        }
        return self._pick(options.get(self.current_emotion, ["我在这儿。"]))

    def _empathy_line(self, intents: List[str]) -> str:
        if "anxiety" in intents:
            return "听起来你最近绷得很紧，这种累是会慢慢压人的。"
        if "fatigue" in intents:
            return "你已经撑了很久了，疲惫本身就值得被认真对待。"
        if "gratitude" in intents:
            return "你愿意表达谢意，我会把这份信任收好。"
        if "question" in intents:
            return "这个问题很实际，我们可以一起拆开看。"
        return "我听到了，而且我会跟着你的节奏。"

    def _memory_hint(self, user_text: str, memories: List[MemoryItem]) -> str:
        low_info = {"你好", "hi", "hello", "在吗", "嗯", "哦", "随便吧", "可以", "好吧"}
        for mem in memories:
            content = mem.content.strip()
            canonical = re.sub(r"[，。！？,.!?\s]+", "", content.lower())
            if canonical in low_info or len(canonical) <= 3:
                continue
            user_canonical = re.sub(r"[，。！？,.!?\s]+", "", user_text.lower())
            if (canonical in user_canonical) or (user_canonical in canonical):
                continue
            if content != user_text:
                return f"我记得你之前提到过“{mem.content}”，这次我们可以接着往前走。"
        return ""

    def _suggestion_line(self, intents: List[str]) -> str:
        if "anxiety" in intents:
            return "先只做一个 5 分钟的小动作，比如列出眼下最可控的第一步。"
        if "fatigue" in intents:
            return "先补一杯水，再给自己一个短休息，哪怕只有 10 分钟。"
        if "question" in intents:
            return "我建议先确认目标、限制和可用资源，这样答案会更稳。"
        if "greeting" in intents:
            return "今天我们可以先从一件小事开始，让状态热起来。"
        return "如果你愿意，我可以先帮你把事情排一个轻重顺序。"

    def _follow_up_question(self, intents: List[str]) -> str:
        if "anxiety" in intents:
            return "你现在最担心的，是结果不确定，还是过程太挤？"
        if "fatigue" in intents:
            return "今天最耗你电量的那件事是什么？"
        if "question" in intents:
            return "你更希望我给你快速结论，还是分步骤推演？"
        if "greeting" in intents:
            return "你想先聊今天发生了什么，还是先定一个小目标？"
        return "你现在最希望我先帮你处理哪一块？"

    def _style_line(self) -> str:
        if self.personality.tsundere >= 60 and self.personality.care >= 55:
            return "别误会，我只是看不惯你一个人硬扛。"
        if self.personality.care >= 60:
            return "我会在这儿盯着进度，你不用一个人撑着。"
        if self.personality.independence >= 60:
            return "你其实比自己想的更稳，我在旁边做辅助就够了。"
        return ""

    def _detect_intents(self, user_text: str) -> List[str]:
        text = user_text.lower()
        intents: List[str] = []

        if any(w in user_text for w in ("焦虑", "压力", "紧张", "崩溃", "担心", "害怕")):
            intents.append("anxiety")
        if any(w in user_text for w in ("累", "困", "疲惫", "没电", "不想动")):
            intents.append("fatigue")
        if any(w in text for w in ("你好", "hi", "hello", "在吗", "早上好", "上午好", "中午好", "下午好", "晚上好", "晚安", "早安")):
            intents.append("greeting")
        if any(w in user_text for w in ("谢谢", "感谢")):
            intents.append("gratitude")
        if any(w in user_text for w in ("你回来", "去哪", "去哪里", "去哪玩", "在干嘛", "在做什么")):
            intents.append("pet_status_chat")
        if "?" in text or "？" in user_text or any(w in user_text for w in ("怎么", "如何", "为什么", "吗")):
            intents.append("question")

        return intents

    @staticmethod
    def _is_pure_greeting(intents: List[str]) -> bool:
        blocking = {"anxiety", "fatigue", "question", "pet_status_chat"}
        return ("greeting" in intents) and (not any(k in intents for k in blocking))

    @staticmethod
    def _wants_direct_conclusion(user_text: str) -> bool:
        cues = (
            "给我结论",
            "直接结论",
            "想好了告诉我",
            "别问我",
            "不要询问我",
            "直接告诉我",
            "就说结论",
        )
        return any(c in user_text for c in cues)

    def _extract_new_name(self, user_text: str) -> Optional[str]:
        text = user_text.strip()
        patterns = [
            r"(?:那今天开始你叫|从今天起你叫|你以后叫|改名叫)\s*([A-Za-z0-9_\-\u4e00-\u9fa5]{1,12})",
            r"(?:你就叫|叫你)\s*([A-Za-z0-9_\-\u4e00-\u9fa5]{1,12})(?:吧|了)?$",
        ]
        candidate = ""
        for p in patterns:
            m = re.search(p, text)
            if m:
                candidate = m.group(1).strip()
                break
        if not candidate:
            return None
        blocked: Set[str] = {"你", "我", "宠物", "桌宠"}
        blocked_tokens = ("什么", "啥", "吗", "名字")
        if candidate in blocked or any(tok in candidate for tok in blocked_tokens):
            return None
        return candidate

    @staticmethod
    def _is_name_query(user_text: str) -> bool:
        cues = (
            "你叫什么",
            "你叫啥",
            "你叫什么名字",
            "你还记得你叫什么",
            "你还记得你叫什么名字",
            "你的名字",
        )
        return any(c in user_text for c in cues)

    @staticmethod
    def _is_identity_query(user_text: str) -> bool:
        cues = ("你是谁", "你是干嘛的", "你是什么", "介绍一下你自己")
        return any(c in user_text for c in cues)

    @staticmethod
    def _is_sing_request(user_text: str) -> bool:
        cues = ("唱", "哼", "点歌", "会唱什么歌", "来一段")
        return any(c in user_text for c in cues)

    @staticmethod
    def _extract_song_title(user_text: str) -> Optional[str]:
        m = re.search(r"《([^》]{1,24})》", user_text)
        if m:
            return m.group(1).strip()
        m = re.search(r"(?:唱|来一段|点歌)\s*([A-Za-z0-9\u4e00-\u9fa5_\-\s]{2,24})", user_text)
        if not m:
            return None
        raw = m.group(1).strip()
        blocked = ("会唱什么歌", "什么歌", "一段", "一下")
        if any(b in raw for b in blocked):
            return None
        return raw

    @staticmethod
    def _extract_language_mode(user_text: str) -> Optional[str]:
        text = user_text.lower()
        mix_cues = (
            "中英混合",
            "中英文混合",
            "双语模式",
            "bilingual",
            "mix mode",
            "中英夹杂",
            "夹点英文",
            "说英文",
            "切换英文",
        )
        zh_cues = ("纯中文", "只说中文", "切回中文", "中文模式", "关闭英文")
        if any(c in text for c in mix_cues):
            return "mix"
        if any(c in text for c in zh_cues):
            return "zh"
        return None

    @staticmethod
    def _sanitize_language_mode(mode: str) -> str:
        return "mix" if mode == "mix" else "zh"

    @staticmethod
    def _contains_english(text: str) -> bool:
        return bool(re.search(r"[A-Za-z]{2,}", text))

    def _reply_language_instruction(self, user_text: str) -> str:
        if self.language_mode == "mix" or self._contains_english(user_text):
            return "以中文为主，可自然夹少量英文短语（英文不超过30%）"
        return "用中文"

    @staticmethod
    def _sanitize_pet_name(name: str) -> str:
        candidate = (name or "").strip()
        if not candidate:
            return "小赛博"
        if len(candidate) > 12:
            return "小赛博"
        blocked_tokens = ("什么", "啥", "吗", "名字", "你叫", "叫什么")
        if any(tok in candidate for tok in blocked_tokens):
            return "小赛博"
        if re.search(r"[，。！？,.!?]", candidate):
            return "小赛博"
        return candidate

    def _name_correction_reply(self, user_text: str) -> Optional[str]:
        # 如果用户本轮在改名，直接走改名逻辑，不纠正。
        if self._extract_new_name(user_text):
            return None
        called = self._extract_called_name(user_text)
        if not called:
            return None
        if called.lower() == self.pet_name.lower():
            return None
        return (
            f"我现在的名字是“{self.pet_name}”哦。"
            f"如果你想改名，直接说“那今天开始你叫XXX”就行，我会记住。"
        )

    @staticmethod
    def _extract_called_name(user_text: str) -> Optional[str]:
        text = user_text.strip()
        # 例如：下午好啊，小q / 喂小q / 小q你在吗
        patterns = [
            r"[，,\s](小[^\s，,。！？!?]{0,10})",
            r"^(小[^\s，,。！？!?]{0,10})[，,\s]",
            r"(?:喂|嘿|嗨)\s*(小[^\s，,。！？!?]{0,10})",
        ]
        for p in patterns:
            m = re.search(p, text, re.IGNORECASE)
            if m:
                return m.group(1).strip()
        return None

    def _hydrate_memory_from_store(self) -> None:
        history = self.store.load_recent_conversations(limit=30)
        for role, content in history:
            self.memory_system.add_dialogue(role, content)
            if role == "user" and self._is_informative_text(content):
                self.memory_system.add_memory(content, mem_type="history", importance=0.45)

    @staticmethod
    def _is_informative_text(text: str) -> bool:
        content = text.strip()
        canonical = re.sub(r"[，。！？,.!?\s]+", "", content.lower())
        if len(canonical) < 4:
            return False
        low_info = {"你好", "hello", "hi", "嗯", "哦", "可以", "随便吧", "在吗", "好的", "好吧"}
        if canonical in low_info:
            return False
        # 纯问候/寒暄不进入长期知识记忆，避免污染“查资料”能力。
        greeting_tokens = ("下午好", "上午好", "晚上好", "早上好", "早安", "晚安", "宝贝")
        if any(token in canonical for token in greeting_tokens) and len(canonical) <= 14:
            return False
        return True

    @staticmethod
    def _canonical_text(text: str) -> str:
        return re.sub(r"[，。！？,.!?\s]+", "", text.lower()).strip()

    def _memory_matches_query(self, memory_text: str, canonical_query: str) -> bool:
        if not canonical_query:
            return False
        mem = self._canonical_text(memory_text)
        if not mem:
            return False
        if canonical_query in mem:
            return True
        # 英文场景：至少一个长度>=3的词被命中
        words = re.findall(r"[a-z0-9]{3,}", canonical_query)
        return any(w in mem for w in words)

    def _pick(self, options: List[str]) -> str:
        if len(options) == 1:
            return options[0]
        seed = f"{self.personality.affection}:{self.personality.tsundere}:{len(self.memory_system.short_term)}"
        digest = hashlib.sha256(seed.encode("utf-8")).digest()
        return options[digest[0] % len(options)]

    def _pick_dynamic(self, options: List[str], salt: str, avoid: Optional[str] = None) -> str:
        if len(options) == 1:
            return options[0]
        seed = (
            f"{salt}:{self.personality.affection}:{self.personality.tsundere}:"
            f"{self.personality.independence}:{len(self.memory_system.short_term)}"
        )
        digest = hashlib.sha256(seed.encode("utf-8")).digest()
        idx = digest[0] % len(options)
        picked = options[idx]
        if avoid and picked == avoid:
            picked = options[(idx + 1) % len(options)]
        return picked

    @staticmethod
    def _clean_text(text: str) -> str:
        cleaned = text.replace("```", "").strip()
        if "<think>" in cleaned and "</think>" in cleaned:
            cleaned = cleaned.split("</think>", 1)[-1].strip()
        lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
        compact = " ".join(lines)
        return compact[:280].strip()

    def _post_process_reply(self, user_text: str, reply: str) -> str:
        cleaned = reply.strip()
        if not self._has_greeting_intent(user_text):
            for token in ("下午好", "早上好", "中午好", "晚上好"):
                cleaned = cleaned.replace(token + "，", "")
                cleaned = cleaned.replace(token + "。", "")
                cleaned = cleaned.replace(token, "")
        prev = self._last_pet_reply()
        if prev and cleaned == prev:
            cleaned = cleaned + " 我继续在这儿陪你。"
        if self.language_mode == "mix" and not self._contains_english(cleaned):
            bilingual_tail = self._pick_dynamic(
                [" 我会陪着你，step by step.", " 我在这儿，let's keep going.", " 慢慢来，we got this."],
                f"mix-tail:{user_text}:{len(self.memory_system.short_term)}",
            )
            cleaned = cleaned + bilingual_tail
        return re.sub(r"\s+", " ", cleaned).strip()

    @staticmethod
    def _has_greeting_intent(user_text: str) -> bool:
        text = user_text.lower()
        return any(w in text for w in ("你好", "hi", "hello", "早上好", "中午好", "下午好", "晚上好", "早安", "晚安"))

    def _last_pet_reply(self) -> str:
        for role, content in reversed(self.memory_system.short_term):
            if role == "pet":
                return str(content).strip()
        return ""

    def _clean_llm_reply(self, text: str, user_text: str) -> Optional[str]:
        cleaned = self._clean_text(text)
        if not cleaned:
            return None
        lowered = cleaned.lower()
        forbidden = [
            "已读",
            "收到",
            "作为ai",
            "作为一个ai",
            "语言模型",
            "assistant",
            "chatgpt",
            "我无法",
            "我不能",
            "wanna",
            "try some",
        ]
        if any(word in lowered for word in forbidden):
            return None
        if any(ch in cleaned for ch in ("☀", "🌈", "😊", "😂", "🤖")):
            return None
        letters = re.findall(r"[A-Za-z]", cleaned)
        english_limit = 80 if (self.language_mode == "mix" or self._contains_english(user_text)) else 10
        if len(letters) >= english_limit:
            return None
        # 如果模型提到了宠物名（大小写不敏感），必须是自我介绍语境，避免把宠物名当用户称呼。
        pet_name_lower = self.pet_name.lower() if self.pet_name else ""
        if pet_name_lower and pet_name_lower in lowered:
            self_ref_ok = any(
                phrase.lower() in lowered
                for phrase in (
                    f"我叫{self.pet_name}",
                    f"我是{self.pet_name}",
                    f"{self.pet_name}在这儿",
                    f"{self.pet_name}已上线",
                )
            )
            if not self_ref_ok:
                return None
        if not self._is_relevant_reply(user_text, cleaned):
            return None
        if len(cleaned) < 8:
            return None
        return cleaned

    def _is_relevant_reply(self, user_text: str, reply: str) -> bool:
        context_text = " ".join(self._recent_user_messages(limit=3) + [user_text])
        stale_topics = ["彩虹", "太阳", "甜点", "日记", "飞檐走壁", "天气"]
        for topic in stale_topics:
            if topic in reply and topic not in context_text:
                return False
        return True

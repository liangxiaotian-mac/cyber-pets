from __future__ import annotations

import os
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, scrolledtext

from .models import PetContext
from .notification_watcher import NotificationWatcher
from .ollama_bootstrap import ensure_ollama_ready, ollama_reachable
from .pet import CyberPet
from .speech import SpeechEngine
from .system_actions import SystemActions


class DesktopPetApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Cyber Pets")
        self.root.geometry("420x560+60+80")
        self.root.configure(bg="#fff7ee")
        self.root.attributes("-topmost", True)

        self._drag_start_x = 0
        self._drag_start_y = 0

        self.pet = CyberPet()
        self.speech = SpeechEngine()
        self.system_actions = SystemActions()
        self.allow_system_actions = os.environ.get("CYBER_PETS_ENABLE_SYSTEM_ACTIONS", "1").strip() in {"1", "true", "True"}
        self.notification_announce_enabled = os.environ.get("CYBER_PETS_ENABLE_NOTIFICATION_ANNOUNCE", "0").strip() in {"1", "true", "True"}
        self.notification_watcher = NotificationWatcher(
            on_title=self._on_notification_title,
            on_status=lambda m: self.root.after(0, lambda: self._append_system(f"通知: {m}")),
        )
        self.last_action = ""

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.speech.prepare(on_progress=lambda m: self._append_system(m))
        self._boot_llm()
        greeting = self.pet.startup_greeting(datetime.now().hour)
        self._append_pet(greeting)
        self.speech.speak(greeting, self.pet.current_emotion)
        if self.notification_announce_enabled:
            self._start_notification_announce()

    def _build_ui(self) -> None:
        header = tk.Frame(self.root, bg="#ffd8a8", height=42)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        header.bind("<ButtonPress-1>", self._start_drag)
        header.bind("<B1-Motion>", self._on_drag)

        title = tk.Label(header, text="Cyber Pets 悬浮桌宠", bg="#ffd8a8", fg="#3d2b1f", font=("Helvetica", 12, "bold"))
        title.pack(side=tk.LEFT, padx=10)

        self.topmost_var = tk.BooleanVar(value=True)
        top_btn = tk.Checkbutton(
            header,
            text="置顶",
            bg="#ffd8a8",
            variable=self.topmost_var,
            command=self._toggle_topmost,
        )
        top_btn.pack(side=tk.RIGHT, padx=8)

        ctrl = tk.Frame(self.root, bg="#fff7ee")
        ctrl.pack(fill=tk.X, padx=10, pady=(8, 4))
        tk.Label(ctrl, text="透明度", bg="#fff7ee", fg="#5b4634").pack(side=tk.LEFT)
        self.alpha = tk.DoubleVar(value=1.0)
        alpha_scale = tk.Scale(
            ctrl,
            from_=0.55,
            to=1.0,
            resolution=0.05,
            orient=tk.HORIZONTAL,
            variable=self.alpha,
            command=self._set_alpha,
            length=180,
            bg="#fff7ee",
            highlightthickness=0,
        )
        alpha_scale.pack(side=tk.LEFT, padx=8)
        self.notify_var = tk.BooleanVar(value=self.notification_announce_enabled)
        notify_btn = tk.Checkbutton(
            ctrl,
            text="通知播报",
            bg="#fff7ee",
            variable=self.notify_var,
            command=self._toggle_notification_announce,
        )
        notify_btn.pack(side=tk.RIGHT, padx=6)
        test_notify_btn = tk.Button(
            ctrl,
            text="测试播报",
            command=self._test_notification_announce,
            bg="#ffe7c6",
            fg="#3d2b1f",
            relief=tk.FLAT,
        )
        test_notify_btn.pack(side=tk.RIGHT, padx=6)

        self.chat = scrolledtext.ScrolledText(self.root, wrap=tk.WORD, font=("Helvetica", 11), bg="#fffdf7", fg="#2f241c")
        self.chat.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)
        self.chat.configure(state=tk.DISABLED)

        input_bar = tk.Frame(self.root, bg="#fff7ee")
        input_bar.pack(fill=tk.X, padx=10, pady=(0, 10))
        self.entry = tk.Entry(input_bar, font=("Helvetica", 11))
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entry.bind("<Return>", self._on_send)
        send_btn = tk.Button(input_bar, text="发送", command=self._on_send, bg="#ffb870", fg="#2d2014", relief=tk.FLAT)
        send_btn.pack(side=tk.LEFT, padx=(8, 0))

    def _boot_llm(self) -> None:
        model = os.environ.get("CYBER_PETS_OLLAMA_MODEL", "qwen2.5:3b").strip()
        base_url = os.environ.get("CYBER_PETS_OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
        auto_setup = os.environ.get("CYBER_PETS_AUTO_SETUP_OLLAMA", "1").strip() not in {"0", "false", "False"}
        auto_pull = os.environ.get("CYBER_PETS_AUTO_PULL_MODEL", "1").strip() not in {"0", "false", "False"}
        ok, reason = ensure_ollama_ready(
            model=model,
            base_url=base_url,
            auto_install=auto_setup,
            auto_pull=auto_pull,
            on_progress=lambda m: self._append_system(f"[启动] {m}"),
        )
        if ok and ollama_reachable(base_url):
            self._append_system(f"LLM 已启用: {model}")
        else:
            self._append_system(f"LLM 未就绪({reason})，当前使用本地规则。")

    def _on_send(self, _event: object = None) -> None:
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, tk.END)
        self._append_user(text)
        self._handle_text(text)

    def _handle_text(self, text: str) -> None:
        parsed = self.system_actions.parse(text)
        if (not parsed) and (self.last_action == "knowledge_query") and self._looks_like_topic_fragment(text):
            parsed = ("knowledge_query", {"query": text.strip()})

        if parsed:
            action, args = parsed
            if (not self.allow_system_actions) and self._action_requires_authorization(action):
                self._append_pet("我识别到你在请求系统操作，但当前未授权。请重启并开启 CYBER_PETS_ENABLE_SYSTEM_ACTIONS=1。")
                return
            if action == "knowledge_query":
                query = str(args.get("query", "")).strip()
                local = self.pet.lookup_local_knowledge(query)
                if local:
                    self._append_pet(local)
                    self.speech.speak(local, self.pet.current_emotion)
                else:
                    result = self.system_actions.lookup_google_summary(query)
                    self._append_pet(result.message)
                    self.speech.speak(result.message, self.pet.current_emotion)
                    if result.ok and "我帮你查了" in result.message:
                        self.pet.learn_knowledge(query, result.message)
                self.last_action = action
                return

            if self._action_needs_confirmation(action):
                preview = self._action_preview(action, args)
                if not messagebox.askyesno("系统操作确认", preview):
                    self._append_pet("好的，我先不执行这个操作。")
                    self.speech.speak("好的，我先不执行这个操作。", self.pet.current_emotion)
                    return

            if action == "clear_memory":
                self.pet.clear_memory()
                out = "已完成，记忆已清除。"
                self._append_pet(out)
                self.speech.speak(out, self.pet.current_emotion)
            else:
                result = self.system_actions.execute(action, args)
                self._append_pet(result.message)
            self.last_action = action
            return

        now = datetime.now()
        context = self._build_context(text, now.hour)
        reply = self.pet.interact(text, context)
        self._append_pet(reply)
        self.speech.speak(reply, self.pet.current_emotion)
        self.last_action = ""

    def _toggle_notification_announce(self) -> None:
        enabled = bool(self.notify_var.get())
        if enabled:
            ok = messagebox.askyesno(
                "通知播报授权",
                "将开启“读取系统通知标题并语音播报”。\n"
                "首次可能需要你在系统设置里授权（辅助功能/自动化/通知相关权限）。\n"
                "是否继续开启？",
            )
            if not ok:
                self.notify_var.set(False)
                return
            self._start_notification_announce()
            return
        self.notification_watcher.stop()
        self.notification_announce_enabled = False
        self._append_system("通知播报已关闭。")

    def _start_notification_announce(self) -> None:
        self.notification_watcher.start()
        self.notification_announce_enabled = True
        self._append_system("通知播报已开启（仅播报标题）。")

    def _on_notification_title(self, title: str) -> None:
        self.root.after(0, lambda: self._announce_notification_title(title))

    def _announce_notification_title(self, title: str) -> None:
        if not self.notification_announce_enabled:
            return
        out = f"收到新通知，标题：{title}"
        self._append_pet(out)
        self.speech.speak(out, self.pet.current_emotion)

    def _test_notification_announce(self) -> None:
        out = "通知播报测试：如果你听到这句，语音链路是正常的。"
        self._append_system(out)
        self.speech.speak(out, self.pet.current_emotion)

    def _on_close(self) -> None:
        self.notification_watcher.stop()
        self.speech.stop()
        self.root.destroy()

    def _append_user(self, text: str) -> None:
        self._append_line(f"你: {text}")

    def _append_pet(self, text: str) -> None:
        self._append_line(f"宠物: {text}")

    def _append_system(self, text: str) -> None:
        self._append_line(f"系统: {text}")

    def _append_line(self, line: str) -> None:
        self.chat.configure(state=tk.NORMAL)
        self.chat.insert(tk.END, line + "\n")
        self.chat.see(tk.END)
        self.chat.configure(state=tk.DISABLED)

    def _toggle_topmost(self) -> None:
        self.root.attributes("-topmost", bool(self.topmost_var.get()))

    def _set_alpha(self, _value: str) -> None:
        self.root.attributes("-alpha", float(self.alpha.get()))

    def _start_drag(self, event: tk.Event) -> None:
        self._drag_start_x = event.x
        self._drag_start_y = event.y

    def _on_drag(self, event: tk.Event) -> None:
        x = self.root.winfo_x() + event.x - self._drag_start_x
        y = self.root.winfo_y() + event.y - self._drag_start_y
        self.root.geometry(f"+{x}+{y}")

    @staticmethod
    def _build_context(text: str, hour: int) -> PetContext:
        weather = "neutral"
        if any(k in text for k in ("下雨", "雨天", "暴雨", "阴天")):
            weather = "rain"
        elif any(k in text for k in ("晴", "太阳", "晴天")):
            weather = "sunny"
        severe_negative = any(k in text for k in ("滚", "走吧", "别烦我", "闭嘴", "讨厌", "不想聊", "拒绝", "不必了"))
        medium_negative = any(k in text for k in ("生气", "愤怒", "烦", "烦躁", "伤心", "难过", "不高兴", "脾气差", "算了"))
        mild_negative = any(k in text for k in ("累", "焦虑", "难受", "压力", "崩溃", "不想", "不看"))
        if severe_negative:
            interaction_score = 0.05
        elif medium_negative:
            interaction_score = 0.18
        elif mild_negative:
            interaction_score = 0.30
        else:
            interaction_score = 0.9
        return PetContext(weather=weather, hour=hour, interaction_score=interaction_score, ignored_hours=0.0)

    @staticmethod
    def _looks_like_topic_fragment(text: str) -> bool:
        content = text.strip()
        if not content:
            return False
        if len(content) > 20:
            return False
        return all(ch not in content for ch in ("。", "！", "?", "？", "，"))

    @staticmethod
    def _action_requires_authorization(action: str) -> bool:
        read_only = {"weather_query", "lookup_place", "get_time", "get_year", "get_period", "get_date", "get_location", "knowledge_query"}
        return action not in read_only

    @staticmethod
    def _action_needs_confirmation(action: str) -> bool:
        no_confirm = {"get_time", "get_year", "get_period", "get_date", "get_location", "knowledge_query"}
        return action not in no_confirm

    @staticmethod
    def _action_preview(action: str, args: dict) -> str:
        weather_loc = args.get("location") or "当前地区"
        return {
            "create_folder": f"在桌面创建文件夹: {args.get('name', '')}",
            "write_doc": f"在桌面创建 Word 文档: {args.get('title', '')}.docx",
            "write_note": f"在桌面创建文本日记: {args.get('title', '')}.txt",
            "rename_latest_diary_to_date": "将最近日记重命名为今天日期",
            "add_todo": f"添加待办: {args.get('content', '')}",
            "open_url": f"打开链接: {args.get('url', '')}",
            "weather_query": f"联网查询天气: {weather_loc}",
            "lookup_place": f"联网查询地点: {args.get('query', '')}",
            "clear_memory": "清除当前聊天记忆",
        }.get(action, action)


def main() -> None:
    root = tk.Tk()
    app = DesktopPetApp(root)
    app.entry.focus_set()
    root.mainloop()


if __name__ == "__main__":
    main()

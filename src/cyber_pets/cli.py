from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from typing import Callable

from .models import PetContext
from .notification_watcher import NotificationWatcher
from .ollama_bootstrap import ensure_ollama_ready, ollama_reachable
from .pet import CyberPet
from .speech import SpeechEngine
from .system_actions import SystemActions


def main() -> None:
    _enable_line_editing()
    reporter = _startup_reporter()
    reporter("Cyber Pets MVP 启动中")
    model = os.environ.get("CYBER_PETS_OLLAMA_MODEL", "qwen2.5:3b").strip()
    base_url = os.environ.get("CYBER_PETS_OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    auto_setup = os.environ.get("CYBER_PETS_AUTO_SETUP_OLLAMA", "1").strip() not in {"0", "false", "False"}
    auto_pull = os.environ.get("CYBER_PETS_AUTO_PULL_MODEL", "1").strip() not in {"0", "false", "False"}
    reporter(f"准备 LLM：model={model}, base_url={base_url}")
    ok, reason = ensure_ollama_ready(
        model=model,
        base_url=base_url,
        auto_install=auto_setup,
        auto_pull=auto_pull,
        on_progress=reporter,
    )
    if ok and ollama_reachable(base_url):
        reporter(f"LLM: Ollama 已启用，模型={model}，服务={base_url}")
    else:
        reporter(f"LLM: Ollama 未就绪({reason})，当前使用内置规则引擎。")
    reporter("初始化宠物核心")
    pet = CyberPet()
    speech = SpeechEngine()
    speech.prepare(on_progress=reporter)
    system_actions = SystemActions()
    allow_system_actions = os.environ.get("CYBER_PETS_ENABLE_SYSTEM_ACTIONS", "0").strip() in {"1", "true", "True"}
    if allow_system_actions:
        print("系统权限: 已开启（执行前会二次确认）", flush=True)
    else:
        print("系统权限: 未开启（设置 CYBER_PETS_ENABLE_SYSTEM_ACTIONS=1 可开启）", flush=True)
    print("Cyber Pets MVP 已启动，输入 q 退出。", flush=True)
    greeting = pet.startup_greeting(datetime.now().hour)
    print("宠物:", greeting, flush=True)
    speech.speak(greeting, pet.current_emotion)
    last_action = ""
    notification_announce_enabled = os.environ.get("CYBER_PETS_ENABLE_NOTIFICATION_ANNOUNCE", "0").strip() in {"1", "true", "True"}
    notification_debug = os.environ.get("CYBER_PETS_NOTIFICATION_DEBUG", "0").strip() in {"1", "true", "True"}
    notification_dump_all = os.environ.get("CYBER_PETS_NOTIFICATION_DUMP_ALL", "0").strip() in {"1", "true", "True"}

    def on_notification_title(title: str) -> None:
        out = f"收到新通知，标题：{title}"
        print(f"\n宠物: {out}", flush=True)
        speech.speak(out, pet.current_emotion)

    def on_notification_status(msg: str) -> None:
        if notification_debug or notification_dump_all:
            print(f"[通知] {msg}", flush=True)

    watcher = NotificationWatcher(on_title=on_notification_title, on_status=on_notification_status)
    if notification_announce_enabled:
        watcher.start()
        if notification_debug or notification_dump_all:
            print("[通知] 已开启通知标题播报（仅标题）。", flush=True)
    else:
        if notification_debug or notification_dump_all:
            print("[通知] 未开启（设置 CYBER_PETS_ENABLE_NOTIFICATION_ANNOUNCE=1 可开启）。", flush=True)

    try:
        while True:
            text = input("你: ").strip()
            if text.lower() in {"q", "quit", "exit"}:
                break
            if text in {"通知自检", "测试通知", "通知测试"}:
                if _emit_test_notification():
                    out = "已发送测试通知，请留意是否播报标题。"
                else:
                    out = "发送测试通知失败，请检查系统是否允许 osascript。"
                print(f"宠物: {out}")
                speech.speak(out, pet.current_emotion)
                continue

            parsed = system_actions.parse(text)
            if (not parsed) and (last_action == "knowledge_query") and _looks_like_topic_fragment(text):
                parsed = ("knowledge_query", {"query": text.strip()})
            if parsed:
                action, args = parsed
                if (not allow_system_actions) and _action_requires_authorization(action):
                    print("宠物: 我识别到你在请求系统操作，但当前未授权。")
                    print("宠物: 请用 `CYBER_PETS_ENABLE_SYSTEM_ACTIONS=1` 重启后再试。")
                    continue
                if action == "knowledge_query":
                    query = str(args.get("query", "")).strip()
                    local = pet.lookup_local_knowledge(query)
                    if local:
                        print(f"宠物: {local}")
                        speech.speak(local, pet.current_emotion)
                        last_action = action
                        continue
                    result = system_actions.lookup_google_summary(query)
                    if result.ok and "我帮你查了" in result.message:
                        pet.learn_knowledge(query, result.message)
                    prefix = "已完成" if result.ok else "执行失败"
                    out = f"{prefix}，{result.message}"
                    print(f"宠物: {out}")
                    # Knowledge summary is conversational; safe to read aloud.
                    speech.speak(result.message, pet.current_emotion)
                    last_action = action
                    continue
                if not _action_needs_confirmation(action):
                    if action == "clear_memory":
                        pet.clear_memory()
                        out = "已完成，记忆已清除。"
                        print(f"宠物: {out}")
                        speech.speak(out, pet.current_emotion)
                    else:
                        result = system_actions.execute(action, args)
                        prefix = "已完成" if result.ok else "执行失败"
                        out = f"{prefix}，{result.message}"
                        print(f"宠物: {out}")
                    last_action = action
                    continue
                if _confirm_action(action, args):
                    if action == "clear_memory":
                        pet.clear_memory()
                        out = "已完成，记忆已清除。"
                        print(f"宠物: {out}")
                        speech.speak(out, pet.current_emotion)
                    else:
                        result = system_actions.execute(action, args)
                        prefix = "已完成" if result.ok else "执行失败"
                        out = f"{prefix}，{result.message}"
                        print(f"宠物: {out}")
                    last_action = action
                else:
                    out = "好的，我先不执行这个系统操作。"
                    print(f"宠物: {out}")
                    speech.speak(out, pet.current_emotion)
                continue

            now = datetime.now()
            context = _build_context(text, now.hour)
            reply = pet.interact(text, context)
            print("宠物:", reply)
            speech.speak(reply, pet.current_emotion)
            last_action = ""
    finally:
        watcher.stop()
        speech.stop()


def _startup_reporter() -> Callable[[str], None]:
    def report(message: str) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        print(f"[启动 {now}] {message}", flush=True)

    return report


def _enable_line_editing() -> None:
    try:
        import readline  # noqa: F401
    except ImportError:
        pass
    if not sys.stdin.isatty():
        print("提示: 当前不是交互式终端，输入编辑（退格/方向键）可能不可用。")
        print("建议在系统终端中运行：`PYTHONPATH=src python3 -m cyber_pets.cli`")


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
    return PetContext(
        weather=weather,
        hour=hour,
        interaction_score=interaction_score,
        ignored_hours=0.0,
    )


def _confirm_action(action: str, args: dict) -> bool:
    weather_loc = args.get("location") or "当前地区"
    preview = {
        "create_folder": f"在桌面创建文件夹: {args.get('name', '')}",
        "write_doc": f"在桌面创建 Word 文档: {args.get('title', '')}.docx",
        "write_note": f"在桌面创建文本日记: {args.get('title', '')}.txt",
        "rename_latest_diary_to_date": "将最近的日记重命名为今天日期",
        "add_todo": f"添加待办: {args.get('content', '')}",
        "open_url": f"打开链接: {args.get('url', '')}",
        "weather_query": f"联网查询天气: {weather_loc}",
        "lookup_place": f"联网查询地点: {args.get('query', '')}",
        "clear_memory": "清除当前聊天记忆",
    }.get(action, action)
    confirm = input(f"系统操作确认: {preview} (y/N): ").strip().lower()
    return confirm in {"y", "yes"}


def _action_requires_authorization(action: str) -> bool:
    read_only_actions = {"weather_query", "lookup_place", "get_time", "get_year", "get_period", "get_date", "get_location", "knowledge_query"}
    return action not in read_only_actions


def _action_needs_confirmation(action: str) -> bool:
    no_confirm_actions = {"get_time", "get_year", "get_period", "get_date", "get_location", "knowledge_query"}
    return action not in no_confirm_actions


def _looks_like_topic_fragment(text: str) -> bool:
    content = text.strip()
    if not content:
        return False
    if len(content) > 20:
        return False
    return all(ch not in content for ch in ("。", "！", "?", "？", "，"))


def _emit_test_notification() -> bool:
    script = 'display notification "hello" with title "测试通知标题"'
    try:
        subprocess.run(["osascript", "-e", script], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


if __name__ == "__main__":
    main()

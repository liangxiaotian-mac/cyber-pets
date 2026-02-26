from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from typing import Callable, List, Optional, Tuple


class NotificationWatcher:
    def __init__(
        self,
        on_title: Callable[[str], None],
        on_status: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._on_title = on_title
        self._on_status = on_status
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._proc: Optional[subprocess.Popen] = None
        self._last_title = ""
        self._last_title_key = ""
        self._last_emit_ts = 0.0
        self._debug = os.environ.get("CYBER_PETS_NOTIFICATION_DEBUG", "0").strip() in {"1", "true", "True"}
        self._dump_all = os.environ.get("CYBER_PETS_NOTIFICATION_DUMP_ALL", "0").strip() in {"1", "true", "True"}

    def start(self) -> bool:
        if self.running:
            return True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_event.set()
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except (OSError, subprocess.SubprocessError):
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.2)

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _run(self) -> None:
        for cmd in self._command_candidates():
            if self._stop_event.is_set():
                return
            if "--predicate" not in cmd:
                self._status("通知监听已切换兜底模式（无谓词流）。")
            ok = self._run_with_command(cmd)
            if ok:
                return
        self._status("通知监听启动失败：无法读取系统通知日志。")

    def _run_with_command(self, cmd: List[str]) -> bool:
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
        except (OSError, subprocess.SubprocessError):
            return False

        self._status(f"通知监听命令已启动: {' '.join(cmd[:6])} ...")
        self._status("通知监听已启动。首次使用请在系统设置里授权相关权限。")
        assert self._proc.stdout is not None
        started_at = time.time()
        got_any_title = False
        seen_lines = 0
        for line in self._proc.stdout:
            if self._stop_event.is_set():
                break
            seen_lines += 1
            if self._dump_all:
                raw = line.rstrip("\n")
                filtered = self._filter_debug_line(raw)
                if filtered:
                    self._status(f"RAW[{seen_lines}]: {filtered[:320]}")
            elif self._debug and self._is_debug_candidate_line(line):
                snippet = re.sub(r"\s+", " ", line.strip())[:220]
                self._status(f"RAW[{seen_lines}]: {snippet}")
            title = self._extract_title_from_line(line, debug=self._debug or self._dump_all, emit_debug=self._status)
            if not title:
                title = self._extract_fallback_title_from_line(line)
            if not title:
                if (not got_any_title) and (time.time() - started_at) > 15:
                    self._status("监听中：尚未捕获到通知标题。你可以先发一条测试通知。")
                    started_at = time.time() + 3600
                continue
            if self._is_duplicate(title):
                continue
            got_any_title = True
            self._on_title(title)

        if self._stop_event.is_set():
            self._status("通知监听已停止。")
            return True
        code = self._proc.returncode
        self._status(f"通知监听进程退出 code={code}, lines={seen_lines}，将尝试其他监听方式。")
        return False

    @staticmethod
    def _command_candidates() -> List[List[str]]:
        strict_predicate = (
            '(process == "usernoted") || '
            '(process == "NotificationCenter") || '
            '(subsystem == "com.apple.usernotifications") || '
            '(eventMessage CONTAINS[c] "UNNotificationRequest") || '
            '(eventMessage CONTAINS[c] "Delivering notification request")'
        )
        wide_predicate = (
            '(process == "usernoted") || '
            '(process == "NotificationCenter") || '
            '(senderImagePath CONTAINS[c] "Notification") || '
            '(eventMessage CONTAINS[c] "notification") || '
            '(eventMessage CONTAINS[c] "title")'
        )
        return [
            ["/usr/bin/log", "stream", "--style", "json", "--info", "--debug", "--predicate", strict_predicate],
            ["/usr/bin/log", "stream", "--style", "compact", "--info", "--predicate", strict_predicate],
            ["/usr/bin/log", "stream", "--style", "json", "--info", "--debug", "--predicate", wide_predicate],
            ["/usr/bin/log", "stream", "--style", "compact", "--info", "--predicate", wide_predicate],
            # Last resort: no predicate. Parser and filters will drop unrelated lines.
            ["/usr/bin/log", "stream", "--style", "json", "--info", "--debug"],
        ]

    @staticmethod
    def _extract_title_from_line(
        line: str,
        debug: bool = False,
        emit_debug: Optional[Callable[[str], None]] = None,
    ) -> Optional[str]:
        if not line:
            return None
        text = line.strip()
        if not text:
            return None
        json_title = NotificationWatcher._extract_title_from_json_text(text)
        if json_title and NotificationWatcher._is_valid_title(json_title):
            if debug and emit_debug:
                emit_debug(f"PARSE: 命中 JSON title={json_title}")
            return json_title[:120]
        patterns = (
            r'"title"\s*:\s*"([^"]{1,120})"',
            r"\btitle\s*[=:]\s*Optional\(\"([^\"]{1,120})\"\)",
            r'"eventMessage"\s*:\s*".*?title[=:](?:\\\\\"|\\\")([^\\"]{1,120})',
            r"\bUNNotificationRequest\b.*?\btitle\s*[:=]\s*([^,;<>]{2,120})",
            r"\btitle\s*[=:]\s*\"([^\"]{1,120})\"",
            r"\bTitle\s*[=:]\s*\"([^\"]{1,120})\"",
            r"\btitle\s*[=:]\s*([^,;<>\n]{2,120})",
            r"\bTitle\s*[=:]\s*([^,;<>\n]{2,120})",
        )
        candidates: List[str] = []
        for p in patterns:
            m = re.search(p, text)
            if not m:
                continue
            value = m.group(1).strip().strip('"').strip("'")
            value = value.replace("\\\\", "\\")
            value = value.replace('\\"', '"').replace("\\'", "'").strip().strip('"').strip("'")
            value = value.strip("\\").strip().strip('"').strip("'").strip("\\")
            value = re.sub(r"\s+", " ", value)
            if NotificationWatcher._is_valid_title(value):
                candidates.append(value[:120])
                if debug and emit_debug:
                    emit_debug(f"PARSE: 候选 title={value[:120]}")
        best = NotificationWatcher._choose_best_title(candidates)
        if best:
            if debug and emit_debug:
                emit_debug(f"PARSE: 选择 title={best}")
            return best
        if debug and emit_debug and candidates:
            emit_debug("PARSE: 候选均被过滤")
        return None

    @staticmethod
    def _extract_title_from_json_text(text: str) -> Optional[str]:
        if not (text.startswith("{") and text.endswith("}")):
            return None
        try:
            obj = json.loads(text)
        except (ValueError, TypeError):
            return None
        if not isinstance(obj, dict):
            return None

        candidates: List[str] = []
        direct = obj.get("title")
        if isinstance(direct, str) and direct.strip():
            candidates.append(direct.strip())

        for key in ("eventMessage", "composedMessage", "message"):
            value = obj.get(key)
            if not isinstance(value, str):
                continue
            m = re.search(r"\btitle\s*[=:]\s*\"([^\"]{1,120})\"", value)
            if not m:
                m = re.search(r"\btitle\s*[=:]\s*([^,;<>\n]{2,120})", value)
            if m:
                candidates.append(m.group(1).strip())
        return NotificationWatcher._choose_best_title(candidates)

    @staticmethod
    def _is_valid_title(value: str) -> bool:
        cleaned = value.strip()
        if not cleaned:
            return False
        if len(cleaned) < 2:
            return False
        if any(token in cleaned.lower() for token in (
            "response action",
            "successfully processed by pipeline",
            "ineligible for pipeline",
            "notificationcenter",
            "foreground:",
            "actident",
            "as banner",
            ".alert",
            ".lockscreen",
            "summarizati",
        )):
            return False
        if any(ch in cleaned for ch in ("<", ">", "[", "]", "\\n", "\\t")):
            return False
        # Must contain some meaningful script chars.
        if not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", cleaned):
            return False
        # Drop lines that are mostly punctuation/symbols.
        symbol_count = len(re.findall(r"[^ \u4e00-\u9fffA-Za-z0-9]", cleaned))
        if symbol_count > max(6, int(len(cleaned) * 0.4)):
            return False
        if NotificationWatcher._looks_like_machine_id(cleaned):
            return False
        return True

    @staticmethod
    def _choose_best_title(candidates: List[str]) -> Optional[str]:
        scored: List[Tuple[int, str]] = []
        seen = set()
        for raw in candidates:
            value = re.sub(r"\s+", " ", raw.strip())
            if not value or value in seen:
                continue
            seen.add(value)
            if not NotificationWatcher._is_valid_title(value):
                continue
            scored.append((NotificationWatcher._score_title(value), value))
        if not scored:
            return None
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1]

    @staticmethod
    def _score_title(value: str) -> int:
        score = 0
        if re.search(r"[\u4e00-\u9fff]", value):
            score += 4
        if re.search(r"[a-z]", value):
            score += 2
        if " " in value:
            score += 1
        if len(value) >= 3:
            score += 1
        if NotificationWatcher._looks_like_machine_id(value):
            score -= 10
        return score

    @staticmethod
    def _looks_like_machine_id(value: str) -> bool:
        v = value.strip()
        if re.fullmatch(r"[A-F0-9]{8,}", v):
            return True
        if re.fullmatch(r"[a-f0-9]{16,}", v):
            return True
        if re.fullmatch(r"[A-Za-z0-9]{20,}", v) and not re.search(r"[aeiouAEIOU\u4e00-\u9fff]", v):
            return True
        return False

    @staticmethod
    def _extract_fallback_title_from_line(line: str) -> Optional[str]:
        text = line.strip()
        if not text:
            return None
        low = text.lower()
        if "notificationrecord app:" not in low:
            return None
        # This branch handles macOS logs that hide title/body and only keep bundle id.
        if ("summarizationdisabled" not in low) and ("ineligible for pipeline" not in low):
            return None

        m = re.search(r'app:(?:\\)?\"([^\\"]+)(?:\\)?\"', text)
        if not m:
            return None
        bundle = m.group(1).strip()
        app_name = NotificationWatcher._friendly_app_name(bundle)
        if not app_name:
            return None
        return f"{app_name}（标题不可见）"

    @staticmethod
    def _friendly_app_name(bundle: str) -> str:
        mapping = {
            "com.tencent.xinWeChat": "微信",
            "com.apple.MobileSMS": "信息",
            "com.apple.mail": "邮件",
            "com.apple.reminders": "提醒事项",
            "com.apple.calendar": "日历",
            "com.apple.findmy": "查找",
            "com.microsoft.VSCode": "VS Code",
            "com.google.Chrome": "Chrome",
            "com.apple.Safari": "Safari",
        }
        if bundle in mapping:
            return mapping[bundle]
        parts = bundle.split(".")
        if not parts:
            return ""
        tail = parts[-1].strip()
        if not tail:
            return ""
        return tail

    def _is_duplicate(self, title: str) -> bool:
        now = time.time()
        key = self._title_key(title)
        if (key == self._last_title_key or title == self._last_title) and (now - self._last_emit_ts) < 12.0:
            return True
        self._last_title = title
        self._last_title_key = key
        self._last_emit_ts = now
        return False

    @staticmethod
    def _title_key(title: str) -> str:
        return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", title.lower())

    @staticmethod
    def _is_debug_candidate_line(line: str) -> bool:
        low = line.lower()
        keys = ("title", "notification", "deliver", "usernoted", "eventmessage")
        return any(k in low for k in keys)

    @staticmethod
    def _filter_debug_line(line: str) -> Optional[str]:
        text = line.strip()
        if not text:
            return None
        low = text.lower()
        noisy_keys = (
            '"timestamp"',
            '"machtimestamp"',
            '"timezonename"',
            '"bootuuid"',
            '"senderprogramcounter"',
            '"activityidentifier"',
            '"parentactivityidentifier"',
        )
        if any(k in low for k in noisy_keys):
            return None
        # Trim long date values that don't help parsing.
        text = re.sub(r'"timestamp"\s*:\s*"[^"]+"', '"timestamp":"[hidden]"', text, flags=re.IGNORECASE)
        return text

    def _status(self, msg: str) -> None:
        if self._on_status:
            self._on_status(msg)

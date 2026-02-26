from __future__ import annotations

import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from typing import Callable, List, Optional

from .models import EmotionState


class SpeechEngine:
    def __init__(self) -> None:
        self.enabled = os.environ.get("CYBER_PETS_TTS", "0").strip() in {"1", "true", "True"}
        self.provider = os.environ.get("CYBER_PETS_TTS_PROVIDER", "say").strip().lower()
        self.default_voice = os.environ.get("CYBER_PETS_TTS_VOICE", "").strip()
        self.zh_voice = os.environ.get("CYBER_PETS_TTS_VOICE_ZH", "").strip()
        self.edge_voice = os.environ.get("CYBER_PETS_TTS_EDGE_VOICE", "zh-CN-XiaoxiaoNeural").strip()
        self.auto_setup_edge = os.environ.get("CYBER_PETS_AUTO_SETUP_EDGE_TTS", "1").strip() in {"1", "true", "True"}
        self.edge_install_timeout_sec = self._safe_int(os.environ.get("CYBER_PETS_EDGE_TTS_INSTALL_TIMEOUT", "180"), 180)
        self.default_rate = self._safe_int(os.environ.get("CYBER_PETS_TTS_RATE", "190"), 190)
        self.interrupt = os.environ.get("CYBER_PETS_TTS_INTERRUPT", "1").strip() in {"1", "true", "True"}
        self.max_len = self._safe_int(os.environ.get("CYBER_PETS_TTS_MAX_CHARS", "160"), 160)
        self._proc: Optional[subprocess.Popen] = None
        self._available_voices = self._load_voices()
        self._edge_install_attempted = False
        self._edge_cmd_prefix: Optional[List[str]] = None

    def prepare(self, on_progress: Optional[Callable[[str], None]] = None) -> None:
        if not self.enabled:
            return
        if self.provider != "edge":
            if on_progress:
                on_progress(f"TTS: 使用系统语音 provider={self.provider}")
            return

        if shutil.which("edge-tts"):
            if on_progress:
                on_progress("TTS: edge-tts 已就绪")
            return

        if not self.auto_setup_edge:
            if on_progress:
                on_progress("TTS: 未检测到 edge-tts，且已关闭自动安装。")
            return

        if self._edge_install_attempted:
            return
        self._edge_install_attempted = True
        if on_progress:
            on_progress("TTS: 未检测到 edge-tts，正在自动安装...")
        ok = self._try_install_edge_tts(on_progress=on_progress)
        if on_progress:
            if ok:
                on_progress("TTS: edge-tts 安装完成")
            else:
                on_progress("TTS: edge-tts 安装失败。")

    def speak(self, text: str, emotion: Optional[EmotionState] = None) -> None:
        if not self.enabled:
            return
        plain = self._sanitize_text(text)
        if not plain:
            return
        if self.interrupt:
            self.stop()

        if self.provider == "edge":
            self._speak_with_edge(plain, emotion)
            return
        self._speak_with_say(plain, emotion)

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except (OSError, subprocess.SubprocessError):
                pass

    def _build_command(self, text: str, emotion: Optional[EmotionState]) -> list:
        voice, rate = self._voice_and_rate(emotion, text)
        cmd = ["say", "-r", str(rate)]
        if voice:
            cmd.extend(["-v", voice])
        cmd.append(text)
        return cmd

    def _speak_with_say(self, text: str, emotion: Optional[EmotionState]) -> bool:
        cmd = self._build_command(text, emotion)
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except (OSError, subprocess.SubprocessError):
            return False

    def _speak_with_edge(self, text: str, emotion: Optional[EmotionState]) -> bool:
        edge_cmd = self._resolve_edge_command()
        afplay_bin = shutil.which("afplay")
        if not edge_cmd or not afplay_bin:
            if self.auto_setup_edge and not self._edge_install_attempted:
                self._edge_install_attempted = True
                self._try_install_edge_tts()
                edge_cmd = self._resolve_edge_command()
                afplay_bin = shutil.which("afplay")
            if not edge_cmd or not afplay_bin:
                return False
        if not edge_cmd or not afplay_bin:
            return False

        _, rate = self._voice_and_rate(emotion, text)
        rate_pct = max(-50, min(80, int((rate - 190) * 0.6)))
        rate_flag = f"{rate_pct:+d}%"
        pitch_flag, volume_flag = self._edge_pitch_volume(emotion)
        voice = self.edge_voice or "zh-CN-XiaoxiaoNeural"

        with tempfile.NamedTemporaryFile(prefix="cyber_pets_tts_", suffix=".mp3", delete=False) as f:
            media_path = f.name

        edge_cmd_str = " ".join(shlex.quote(p) for p in edge_cmd)
        edge_with_prosody = (
            f"{edge_cmd_str} --text {shlex.quote(text)} "
            f"--voice {shlex.quote(voice)} --rate {shlex.quote(rate_flag)} "
            f"--pitch {shlex.quote(pitch_flag)} --volume {shlex.quote(volume_flag)} "
            f"--write-media {shlex.quote(media_path)}"
        )
        edge_plain = (
            f"{edge_cmd_str} --text {shlex.quote(text)} "
            f"--voice {shlex.quote(voice)} --rate {shlex.quote(rate_flag)} "
            f"--write-media {shlex.quote(media_path)}"
        )
        script = (
            f"(({edge_with_prosody} >/dev/null 2>&1) || ({edge_plain} >/dev/null 2>&1))"
            f" && {shlex.quote(afplay_bin)} {shlex.quote(media_path)}"
            " || true; "
            f"rm -f {shlex.quote(media_path)}"
        )
        try:
            self._proc = subprocess.Popen(
                ["/bin/bash", "-lc", script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except (OSError, subprocess.SubprocessError):
            return False

    def _try_install_edge_tts(self, on_progress: Optional[Callable[[str], None]] = None) -> bool:
        # Prefer the interpreter currently running this process; fallback to plain pip.
        venv_python = str(Path.cwd() / ".venv" / "bin" / "python")
        candidates = [
            [sys.executable, "-m", "pip", "install", "edge-tts"],
            [venv_python, "-m", "pip", "install", "edge-tts"],
            ["pip3", "install", "edge-tts"],
        ]
        for cmd in candidates:
            if cmd[0].endswith(".venv/bin/python") and not Path(cmd[0]).exists():
                continue
            if on_progress:
                on_progress(f"TTS: 执行安装命令 {' '.join(cmd)}")
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                output_lines: List[str] = []
                assert proc.stdout is not None
                for line in proc.stdout:
                    msg = line.strip()
                    if not msg:
                        continue
                    output_lines.append(msg)
                    if on_progress and self._is_progress_line(msg):
                        on_progress(f"TTS安装: {msg[:120]}")
                proc.wait(timeout=self.edge_install_timeout_sec)
                if proc.returncode != 0:
                    if on_progress:
                        tail = output_lines[-1] if output_lines else "unknown error"
                        on_progress(f"TTS安装失败: {tail[:120]}")
                    continue
                self._edge_cmd_prefix = None
                if self._resolve_edge_command():
                    return True
            except (OSError, subprocess.SubprocessError):
                continue
        return False

    def _resolve_edge_command(self) -> Optional[List[str]]:
        if self._edge_cmd_prefix:
            return self._edge_cmd_prefix

        edge_bin = shutil.which("edge-tts")
        if edge_bin:
            self._edge_cmd_prefix = [edge_bin]
            return self._edge_cmd_prefix

        # Fall back to python module execution if command is not on PATH.
        checkers: List[List[str]] = [
            [sys.executable, "-c", "import edge_tts"],
            [str(Path.cwd() / ".venv" / "bin" / "python"), "-c", "import edge_tts"],
        ]
        for checker in checkers:
            py = checker[0]
            if py.endswith(".venv/bin/python") and not Path(py).exists():
                continue
            try:
                subprocess.run(checker, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._edge_cmd_prefix = [py, "-m", "edge_tts"]
                return self._edge_cmd_prefix
            except (OSError, subprocess.SubprocessError):
                continue
        return None

    @staticmethod
    def _is_progress_line(msg: str) -> bool:
        lowered = msg.lower()
        keys = ("collecting", "downloading", "installing", "successfully", "error", "warning")
        return any(k in lowered for k in keys)

    def _voice_and_rate(self, emotion: Optional[EmotionState], text: str) -> tuple:
        voice = self._pick_voice_for_text(text)
        rate = self.default_rate
        if emotion == EmotionState.HAPPY:
            rate += 18
        elif emotion == EmotionState.CALM:
            rate += 0
        elif emotion == EmotionState.BORED:
            rate -= 8
        elif emotion == EmotionState.SAD:
            rate -= 22
        elif emotion == EmotionState.ANGRY:
            rate += 12
        elif emotion == EmotionState.SLEEPY:
            rate -= 35
        elif emotion == EmotionState.TSUNDERE:
            rate += 6
        rate = max(120, min(260, rate))
        return voice, rate

    @staticmethod
    def _edge_pitch_volume(emotion: Optional[EmotionState]) -> tuple[str, str]:
        if emotion == EmotionState.SAD:
            return ("-4Hz", "-4%")
        if emotion == EmotionState.ANGRY:
            return ("+5Hz", "+2%")
        if emotion == EmotionState.SLEEPY:
            return ("-8Hz", "-8%")
        if emotion == EmotionState.HAPPY:
            return ("+4Hz", "+2%")
        if emotion == EmotionState.TSUNDERE:
            return ("+2Hz", "+1%")
        return ("+0Hz", "+0%")

    def _pick_voice_for_text(self, text: str) -> str:
        if self.default_voice and self._voice_exists(self.default_voice):
            return self.default_voice

        # Prefer Chinese voice when text is mostly Chinese.
        zh_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
        if zh_chars >= 2:
            if self.zh_voice and self._voice_exists(self.zh_voice):
                return self.zh_voice
            for candidate in ("Tingting", "Ting-Ting", "Sin-ji", "Mei-Jia", "Li-Mu"):
                if self._voice_exists(candidate):
                    return candidate
        return ""

    def _sanitize_text(self, text: str) -> str:
        stripped = re.sub(r"^\[[^\]]+\]\s*", "", text.strip())
        stripped = stripped.replace("`", "").replace("*", "")
        stripped = re.sub(r"https?://\S+", " ", stripped)
        stripped = re.sub(r"(?:/[A-Za-z0-9._-]+){2,}", " ", stripped)
        stripped = re.sub(r"\b[A-Za-z0-9_-]{8,}\b", " ", stripped)
        stripped = re.sub(r"([A-Za-z])\1{2,}", r"\1", stripped)
        stripped = re.sub(r"\s+", " ", stripped).strip()
        zh_count = len(re.findall(r"[\u4e00-\u9fff]", stripped))
        en_count = len(re.findall(r"[A-Za-z]", stripped))
        if zh_count == 0 and en_count >= 8:
            return ""
        if len(stripped) > self.max_len:
            stripped = stripped[: self.max_len].rstrip() + "。"
        return stripped

    def _load_voices(self) -> List[str]:
        try:
            output = subprocess.check_output(["say", "-v", "?"], text=True, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return []
        voices = []
        for line in output.splitlines():
            parts = line.strip().split()
            if not parts:
                continue
            voices.append(parts[0])
        return voices

    def _voice_exists(self, voice: str) -> bool:
        if not voice:
            return False
        if not self._available_voices:
            return True
        return voice in self._available_voices

    @staticmethod
    def _safe_int(value: str, fallback: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return fallback

from __future__ import annotations

import os
from pathlib import Path
import re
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
        self.edge_voice = os.environ.get(
            "CYBER_PETS_TTS_EDGE_VOICE", "zh-CN-XiaoxiaoNeural"
        ).strip()
        self.auto_setup_edge = os.environ.get(
            "CYBER_PETS_AUTO_SETUP_EDGE_TTS", "1"
        ).strip() in {"1", "true", "True"}
        self.edge_install_timeout_sec = self._safe_int(
            os.environ.get("CYBER_PETS_EDGE_TTS_INSTALL_TIMEOUT", "180"), 180
        )
        self.default_rate = self._safe_int(
            os.environ.get("CYBER_PETS_TTS_RATE", "190"), 190
        )
        self.interrupt = os.environ.get(
            "CYBER_PETS_TTS_INTERRUPT", "1"
        ).strip() in {"1", "true", "True"}
        self.max_len = self._safe_int(
            os.environ.get("CYBER_PETS_TTS_MAX_CHARS", "160"), 160
        )

        self._proc: Optional[subprocess.Popen] = None
        self._available_voices = self._load_voices()
        self._edge_install_attempted = False
        self._edge_cmd_prefix: Optional[List[str]] = None

    def _strip_emotion_prefix(self, text: str) -> str:
        # 去掉开头类似 [难过] [开心] 这种标签
        return re.sub(r"^\[[^\]]+\]\s*", "", text)
    # --------------------------
    # 公共接口
    # --------------------------

    def prepare(self, on_progress: Optional[Callable[[str], None]] = None) -> None:
        if not self.enabled:
            return

        if self.provider != "edge":
            if on_progress:
                on_progress(f"TTS: 使用系统语音 provider={self.provider}")
            return

        if self._resolve_edge_command():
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

        ok = self._try_install_edge_tts(on_progress)

        if on_progress:
            on_progress("TTS: edge-tts 安装完成" if ok else "TTS: edge-tts 安装失败。")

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
        else:
            self._speak_with_say(plain, emotion)

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except Exception:
                pass

    # --------------------------
    # macOS say
    # --------------------------

    def _build_command(self, text: str, emotion: Optional[EmotionState]) -> list:
        voice, rate = self._voice_and_rate(emotion, text)
        cmd = ["say", "-r", str(rate)]
        if voice:
            cmd.extend(["-v", voice])
        cmd.append(text)
        return cmd

    def _speak_with_say(self, text: str, emotion: Optional[EmotionState]) -> bool:
        try:
            self._proc = subprocess.Popen(
                self._build_command(text, emotion),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except Exception:
            return False

    # --------------------------
    # edge-tts（修复稳定版）
    # --------------------------

    def _speak_with_edge(self, text: str, emotion: Optional[EmotionState]) -> bool:
        text = self._strip_emotion_prefix(text)
        edge_cmd = self._resolve_edge_command()
        afplay_bin = shutil.which("afplay")

        if not edge_cmd or not afplay_bin:
            return False

        _, rate = self._voice_and_rate(emotion, text)
        rate_pct = max(-50, min(80, int((rate - 190) * 0.6)))
        rate_flag = f"{rate_pct:+d}%"

        pitch_flag, volume_flag = self._edge_pitch_volume(emotion)
        voice = self.edge_voice or "zh-CN-XiaoxiaoNeural"

        with tempfile.NamedTemporaryFile(
            prefix="cyber_pets_tts_",
            suffix=".mp3",
            delete=False,
        ) as f:
            media_path = f.name

        cmd_with_prosody = [
            *edge_cmd,
            "--text", text,
            "--voice", voice,
            f"--rate={rate_flag}",
            f"--pitch={pitch_flag}",
            f"--volume={volume_flag}",
            "--write-media", media_path,
        ]

        cmd_plain = [
            *edge_cmd,
            "--text", text,
            "--voice", voice,
            f"--rate={rate_flag}",
            "--write-media", media_path,
        ]

        try:
            # 先尝试带 pitch
            subprocess.run(cmd_with_prosody,
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)

            # 如果文件不存在或为空则 fallback
            if not Path(media_path).exists() or Path(media_path).stat().st_size == 0:
                subprocess.run(cmd_plain,
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)

            if not Path(media_path).exists() or Path(media_path).stat().st_size == 0:
                return False

            self._proc = subprocess.Popen(
                [afplay_bin, media_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            return True

        except Exception:
            return False

    # --------------------------
    # 安装 & 解析
    # --------------------------

    def _try_install_edge_tts(
        self, on_progress: Optional[Callable[[str], None]] = None
    ) -> bool:
        candidates = [
            [sys.executable, "-m", "pip", "install", "edge-tts"],
            ["pip3", "install", "edge-tts"],
        ]

        for cmd in candidates:
            try:
                if on_progress:
                    on_progress(f"TTS: 执行安装命令 {' '.join(cmd)}")

                subprocess.run(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=self.edge_install_timeout_sec,
                )

                if self._resolve_edge_command():
                    return True

            except Exception:
                continue

        return False

    def _resolve_edge_command(self) -> Optional[List[str]]:
        if self._edge_cmd_prefix:
            return self._edge_cmd_prefix

        edge_bin = shutil.which("edge-tts")
        if edge_bin:
            self._edge_cmd_prefix = [edge_bin]
            return self._edge_cmd_prefix

        try:
            subprocess.run(
                [sys.executable, "-c", "import edge_tts"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            self._edge_cmd_prefix = [sys.executable, "-m", "edge_tts"]
            return self._edge_cmd_prefix
        except Exception:
            return None

    # --------------------------
    # 情绪逻辑
    # --------------------------

    def _voice_and_rate(
        self, emotion: Optional[EmotionState], text: str
    ) -> tuple[str, int]:

        voice = self._pick_voice_for_text(text)
        rate = self.default_rate  # 假设默认 190 左右

        if emotion == EmotionState.HAPPY:
            rate += 12
        elif emotion == EmotionState.BORED:
            rate -= 6
        elif emotion == EmotionState.SAD:
            rate -= 15
        elif emotion == EmotionState.ANGRY:
            rate += 18
        elif emotion == EmotionState.SLEEPY:
            rate -= 22
        elif emotion == EmotionState.TSUNDERE:
            rate += 8

        rate = max(130, min(250, rate))
        return voice, rate

    @staticmethod
    def _edge_pitch_volume(emotion: Optional[EmotionState]) -> tuple[str, str]:

        if emotion == EmotionState.SAD:
            return ("-6Hz", "-6%")

        if emotion == EmotionState.ANGRY:
            return ("+8Hz", "+6%")

        if emotion == EmotionState.SLEEPY:
            return ("-10Hz", "-10%")

        if emotion == EmotionState.HAPPY:
            return ("+6Hz", "+4%")

        if emotion == EmotionState.TSUNDERE:
            return ("+3Hz", "-2%")  # 傲娇音量反而略小

        if emotion == EmotionState.BORED:
            return ("-2Hz", "-5%")

        return ("+0Hz", "+0%")

    # --------------------------
    # 文本处理
    # --------------------------

    def _pick_voice_for_text(self, text: str) -> str:
        if self.default_voice and self._voice_exists(self.default_voice):
            return self.default_voice

        zh_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
        if zh_chars >= 2 and self.zh_voice and self._voice_exists(self.zh_voice):
            return self.zh_voice

        return ""

    def _sanitize_text(self, text: str) -> str:
        stripped = re.sub(r"\s+", " ", text.strip())
        if len(stripped) > self.max_len:
            stripped = stripped[: self.max_len].rstrip() + "。"
        return stripped

    def _load_voices(self) -> List[str]:
        try:
            output = subprocess.check_output(
                ["say", "-v", "?"],
                text=True,
                stderr=subprocess.DEVNULL,
            )
            return [line.split()[0] for line in output.splitlines() if line.strip()]
        except Exception:
            return []

    def _voice_exists(self, voice: str) -> bool:
        return not self._available_voices or voice in self._available_voices

    @staticmethod
    def _safe_int(value: str, fallback: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return fallback
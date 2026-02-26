import os
import unittest
from unittest.mock import patch

from cyber_pets.models import EmotionState
from cyber_pets.speech import SpeechEngine


class SpeechTests(unittest.TestCase):
    def test_build_command_with_emotion_rate(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1", "CYBER_PETS_TTS_RATE": "180"}, clear=False):
                engine = SpeechEngine()
                cmd = engine._build_command("你好", EmotionState.SAD)
        self.assertEqual(cmd[0], "say")
        self.assertIn("-r", cmd)
        self.assertIn("158", cmd)  # 180 - 22

    def test_chinese_text_should_pick_chinese_voice(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\nSamantha en_US #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1", "CYBER_PETS_TTS_VOICE": ""}, clear=False):
                engine = SpeechEngine()
                cmd = engine._build_command("你好，今天怎么样", EmotionState.CALM)
        self.assertIn("-v", cmd)
        self.assertIn("Tingting", cmd)

    def test_sanitize_text_removes_emotion_prefix(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1"}, clear=False):
                engine = SpeechEngine()
                cleaned = engine._sanitize_text("[开心]  下午好   我在这儿。")
        self.assertEqual(cleaned, "下午好 我在这儿。")

    def test_speak_calls_say_when_enabled(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1"}, clear=False):
                engine = SpeechEngine()
                with patch("cyber_pets.speech.subprocess.Popen") as popen:
                    engine.speak("你好", EmotionState.CALM)
                    self.assertTrue(popen.called)

    def test_sanitize_text_should_strip_url_and_path_noise(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1"}, clear=False):
                engine = SpeechEngine()
                cleaned = engine._sanitize_text("已打开: https://www.google.com /Users/a/b/c/d")
        self.assertNotIn("http", cleaned)
        self.assertNotIn("/Users", cleaned)

    def test_sanitize_text_should_skip_english_gibberish(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1"}, clear=False):
                engine = SpeechEngine()
                cleaned = engine._sanitize_text("fffggg qwerty asdfgh")
        self.assertEqual(cleaned, "")

    def test_edge_provider_should_not_fallback_to_say_when_missing(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1", "CYBER_PETS_TTS_PROVIDER": "edge"}, clear=False):
                engine = SpeechEngine()
                with patch("cyber_pets.speech.shutil.which", return_value=None):
                    with patch.object(engine, "_try_install_edge_tts", return_value=False):
                        with patch.object(engine, "_speak_with_say", return_value=True) as say_call:
                            engine.speak("你好", EmotionState.CALM)
                            self.assertFalse(say_call.called)

    def test_edge_provider_should_try_edge_when_available(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1", "CYBER_PETS_TTS_PROVIDER": "edge"}, clear=False):
                engine = SpeechEngine()
                with patch.object(engine, "_speak_with_edge", return_value=True) as edge_call:
                    engine.speak("你好", EmotionState.CALM)
                    self.assertTrue(edge_call.called)

    def test_edge_provider_should_try_auto_install_once(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1", "CYBER_PETS_TTS_PROVIDER": "edge"}, clear=False):
                engine = SpeechEngine()
                with patch("cyber_pets.speech.shutil.which", return_value=None):
                    with patch.object(engine, "_try_install_edge_tts", return_value=False) as installer:
                        engine.speak("你好", EmotionState.CALM)
                        engine.speak("再说一遍", EmotionState.CALM)
                self.assertEqual(installer.call_count, 1)

    def test_prepare_should_trigger_install_attempt_for_edge(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1", "CYBER_PETS_TTS_PROVIDER": "edge"}, clear=False):
                engine = SpeechEngine()
                with patch("cyber_pets.speech.shutil.which", return_value=None):
                    with patch.object(engine, "_try_install_edge_tts", return_value=False) as installer:
                        engine.prepare()
                self.assertEqual(installer.call_count, 1)

    def test_resolve_edge_command_should_fallback_to_module(self):
        with patch("cyber_pets.speech.subprocess.check_output", return_value="Tingting zh_CN #\n"):
            with patch.dict(os.environ, {"CYBER_PETS_TTS": "1", "CYBER_PETS_TTS_PROVIDER": "edge"}, clear=False):
                engine = SpeechEngine()
                with patch("cyber_pets.speech.shutil.which", return_value=None):
                    with patch("cyber_pets.speech.subprocess.run", return_value=None):
                        cmd = engine._resolve_edge_command()
        self.assertIsNotNone(cmd)
        self.assertIn("-m", cmd)


if __name__ == "__main__":
    unittest.main()

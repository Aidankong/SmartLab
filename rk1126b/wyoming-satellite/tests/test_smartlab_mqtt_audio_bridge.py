import importlib.util
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace


MODULE_PATH = Path(__file__).resolve().parents[1] / "smartlab_mqtt_audio_bridge.py"


def load_module():
    spec = importlib.util.spec_from_file_location("smartlab_mqtt_audio_bridge", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SmartLabMqttAudioBridgeTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_remaining_length_round_trip(self):
        encoded = self.mod.encode_remaining_length(321)

        value, offset = self.mod.decode_remaining_length(encoded + b"tail", 0)

        self.assertEqual(value, 321)
        self.assertEqual(offset, len(encoded))

    def test_alert_message_prefers_spoken_text(self):
        payload = '{"kind":"face_unknown","message":"ignored","spoken_text":"注意，检测到陌生人"}'.encode("utf-8")

        message = self.mod.alert_message_from_payload(payload)

        self.assertEqual(message, "注意，检测到陌生人")

    def test_alert_message_uses_chinese_kind_fallback(self):
        payload = '{"kind":"face_unknown","message":""}'.encode("utf-8")

        message = self.mod.alert_message_from_payload(payload)

        self.assertEqual(message, "注意，检测到陌生人进入实验室")

    def test_alert_message_does_not_speak_unknown_name_field(self):
        payload = '{"kind":"face_unknown","name":"unknown"}'.encode("utf-8")

        message = self.mod.alert_message_from_payload(payload)

        self.assertEqual(message, "注意，检测到陌生人进入实验室")

    def test_alert_key_groups_same_person_and_kind(self):
        payload = '{"kind":"face_known","name":"aidan","spoken_text":"欢迎回来"}'.encode("utf-8")

        key = self.mod.alert_key_from_payload(payload)

        self.assertEqual(key, "face_known:aidan")

    def test_alert_key_falls_back_to_message(self):
        payload = '{"kind":"test","spoken_text":"智能实验室语音测试"}'.encode("utf-8")

        key = self.mod.alert_key_from_payload(payload)

        self.assertEqual(key, "test:智能实验室语音测试")

    def test_build_piper_command_uses_voice_assets(self):
        command = self.mod.build_piper_command("欢迎回来", "/tmp/out.wav")

        self.assertIn("/opt/piper/runtime/piper", command)
        self.assertIn("--model", command)
        self.assertIn("/opt/piper/voices/zh_CN-huayan-medium.onnx", command)
        self.assertIn("--espeak_data", command)

    def test_add_leading_silence_prepends_quiet_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.wav"
            padded = Path(tmp) / "padded.wav"
            original_frames = b"\x01\x02" * 80
            with wave.open(str(source), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(8000)
                wav.writeframes(original_frames)

            self.mod.add_leading_silence(source, padded, 0.01)

            with wave.open(str(padded), "rb") as wav:
                self.assertEqual(wav.getnchannels(), 1)
                self.assertEqual(wav.getsampwidth(), 2)
                self.assertEqual(wav.getframerate(), 8000)
                self.assertEqual(wav.getnframes(), 160)
                data = wav.readframes(wav.getnframes())
            self.assertEqual(data[:160], b"\x00" * 160)
            self.assertEqual(data[160:], original_frames)

    def test_parser_defaults_to_short_piper_leading_silence(self):
        args = self.mod.build_parser().parse_args([])

        self.assertEqual(args.piper_lead_silence_seconds, 0.2)

    def test_parser_defaults_to_no_alert_cooldown(self):
        args = self.mod.build_parser().parse_args([])

        self.assertEqual(args.cooldown_seconds, 0)

    def test_play_with_piper_reuses_cached_wav_for_repeated_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "tts-cache"
            calls = []

            def fake_run(command, **_kwargs):
                calls.append(list(command))
                if command[0] == "/fake/piper":
                    output_file = command[command.index("--output_file") + 1]
                    with wave.open(output_file, "wb") as wav:
                        wav.setnchannels(1)
                        wav.setsampwidth(2)
                        wav.setframerate(8000)
                        wav.writeframes(b"\x01\x02" * 80)
                return SimpleNamespace(returncode=0)

            args = SimpleNamespace(
                piper_bin="/fake/piper",
                piper_model="/fake/model.onnx",
                piper_espeak_data="",
                piper_timeout=10,
                piper_lead_silence_seconds=0,
                pulse_server="",
                tts_cache_dir=str(cache_dir),
                no_tts_cache=False,
            )
            original_run = self.mod.subprocess.run
            self.mod.subprocess.run = fake_run
            try:
                self.mod.play_with_piper("hello lab", args)
                self.mod.play_with_piper("hello lab", args)
                cache_files = list(cache_dir.iterdir())
            finally:
                self.mod.subprocess.run = original_run

        piper_calls = [call for call in calls if call[0] == "/fake/piper"]
        paplay_calls = [call for call in calls if call[0] == "paplay"]
        self.assertEqual(len(piper_calls), 1)
        self.assertEqual(len(paplay_calls), 2)
        self.assertTrue(cache_files)

    def test_build_espeak_command_uses_pulse_socket(self):
        command = self.mod.build_espeak_command("Smart Lab alert")

        self.assertIn("PULSE_SERVER=unix:/tmp/pulse-socket", command)
        self.assertIn("'Smart Lab alert'", command)


if __name__ == "__main__":
    unittest.main()

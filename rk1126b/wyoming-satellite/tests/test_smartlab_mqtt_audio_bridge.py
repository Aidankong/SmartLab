import importlib.util
import unittest
from pathlib import Path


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
        payload = b'{"kind":"face_unknown","message":"ignored","spoken_text":"Unknown visitor detected"}'

        message = self.mod.alert_message_from_payload(payload)

        self.assertEqual(message, "Unknown visitor detected")

    def test_alert_message_falls_back_for_non_ascii_text(self):
        payload = '{"kind":"face_unknown","message":"检测到陌生人"}'.encode("utf-8")

        message = self.mod.alert_message_from_payload(payload)

        self.assertEqual(message, "Unknown visitor detected")

    def test_build_espeak_command_uses_pulse_socket(self):
        command = self.mod.build_espeak_command("Smart Lab alert")

        self.assertIn("PULSE_SERVER=unix:/tmp/pulse-socket", command)
        self.assertIn("'Smart Lab alert'", command)


if __name__ == "__main__":
    unittest.main()

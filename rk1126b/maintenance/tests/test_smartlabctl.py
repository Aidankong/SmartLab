import importlib.util
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock


MODULE_PATH = Path(__file__).resolve().parents[1] / "smartlabctl.py"


def load_module():
    spec = importlib.util.spec_from_file_location("smartlabctl", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SmartLabCtlTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_sanitize_masks_nested_secrets(self):
        payload = {
            "wifi": {"ssid": "RoboticLab", "password": "test-password", "psk": "secret"},
            "token": "abc123",
            "items": [{"HA_TOKEN": "hidden"}],
        }

        sanitized = self.mod.sanitize(payload)

        encoded = json.dumps(sanitized, ensure_ascii=False)
        self.assertNotIn("test-password", encoded)
        self.assertNotIn("secret", encoded)
        self.assertNotIn("abc123", encoded)
        self.assertEqual(sanitized["wifi"]["ssid"], "RoboticLab")
        self.assertEqual(sanitized["wifi"]["password"], "***")

    def test_build_wpa_supplicant_config_escapes_values(self):
        config = self.mod.build_wpa_supplicant_config('Lab"Net', r"pa\ss")

        self.assertIn('ssid="Lab\\"Net"', config)
        self.assertIn('psk="pa\\\\ss"', config)
        self.assertIn("ctrl_interface=/var/run/wpa_supplicant", config)

    def test_parse_wifi_config_never_returns_password(self):
        config = '''
ctrl_interface=/var/run/wpa_supplicant
network={
    ssid="RoboticLab"
    psk="test-password"
}
'''

        parsed = self.mod.parse_wifi_config(config)

        self.assertEqual(parsed["ssid"], "RoboticLab")
        self.assertNotIn("password", parsed)
        self.assertNotIn("psk", parsed)
        self.assertNotIn("test-password", json.dumps(parsed))

    def test_face_service_running_when_health_endpoint_is_ok(self):
        with mock.patch.object(self.mod, "process_running", return_value=False), mock.patch.object(
            self.mod, "face_health", return_value={"ok": True}
        ), mock.patch.object(self.mod, "tail_file", return_value=""):
            status = self.mod.service_status_one("face")

        self.assertTrue(status["running"])

    def test_voice_service_running_when_mqtt_audio_bridge_is_running(self):
        def fake_process_running(pattern):
            return pattern == "smartlab_mqtt_audio_bridge.py"

        with mock.patch.object(self.mod, "process_running", side_effect=fake_process_running), mock.patch.object(
            self.mod, "tail_file", return_value=""
        ):
            status = self.mod.service_status_one("voice")

        self.assertTrue(status["running"])

    def test_process_running_checks_proc_cmdline_when_ps_is_truncated(self):
        with mock.patch.object(self.mod, "process_lines", return_value=["1173 ? 00:00:00 python3"]), mock.patch.object(
            self.mod, "process_cmdlines", return_value=["python3 /opt/smartlab-voice/smartlab_mqtt_audio_bridge.py"]
        ):
            running = self.mod.process_running("smartlab_mqtt_audio_bridge.py")

        self.assertTrue(running)

    def test_kill_pattern_uses_proc_cmdline_entries(self):
        killed = []

        with mock.patch.object(self.mod, "process_lines", return_value=[]), mock.patch.object(
            self.mod,
            "process_cmdline_entries",
            return_value=[(1173, "python3 /opt/smartlab-voice/smartlab_mqtt_audio_bridge.py")],
        ), mock.patch.object(self.mod.os, "kill", side_effect=lambda pid, _signal: killed.append(pid)):
            result = self.mod.kill_pattern("smartlab_mqtt_audio_bridge.py")

        self.assertEqual(result, [1173])
        self.assertEqual(killed, [1173])

    def test_face_set_updates_ha_webhook_poll_interval_and_masks_token(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.mod.FACE_ENV = Path(tmpdir) / "face.env"
            args = Namespace(
                threshold=None,
                poll=1,
                poll_interval=2.5,
                ha_webhook="http://192.168.10.136:8123/api/webhook/face_detected",
                ha_token="secret-token",
            )
            restart = self.mod.CommandResult(["restart"], 0, "started", "")

            with mock.patch.object(self.mod, "restart_service_one", return_value=restart):
                result = self.mod.face_set(args)

            env = self.mod.load_env(self.mod.FACE_ENV)
            encoded = json.dumps(self.mod.sanitize(result), ensure_ascii=False)

        self.assertEqual(env["FACE_POLL"], "1")
        self.assertEqual(env["POLL_INTERVAL"], "2.5")
        self.assertEqual(env["HA_WEBHOOK"], "http://192.168.10.136:8123/api/webhook/face_detected")
        self.assertEqual(env["HA_TOKEN"], "secret-token")
        self.assertNotIn("secret-token", encoded)
        self.assertIn('"HA_TOKEN": "***"', encoded)


if __name__ == "__main__":
    unittest.main()

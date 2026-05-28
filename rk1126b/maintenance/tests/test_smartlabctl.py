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
                detector_threshold=None,
                min_face_size=None,
                min_blur=None,
                brightness_min=None,
                brightness_max=None,
                poll=1,
                poll_interval=2.5,
                ha_webhook="http://192.168.10.55:8123/api/webhook/face_detected",
                ha_token="secret-token",
            )
            restart = self.mod.CommandResult(["restart"], 0, "started", "")

            with mock.patch.object(self.mod, "restart_service_one", return_value=restart):
                result = self.mod.face_set(args)

            env = self.mod.load_env(self.mod.FACE_ENV)
            encoded = json.dumps(self.mod.sanitize(result), ensure_ascii=False)

        self.assertEqual(env["FACE_POLL"], "1")
        self.assertEqual(env["POLL_INTERVAL"], "2.5")
        self.assertEqual(env["HA_WEBHOOK"], "http://192.168.10.55:8123/api/webhook/face_detected")
        self.assertEqual(env["HA_TOKEN"], "secret-token")
        self.assertNotIn("secret-token", encoded)
        self.assertIn('"HA_TOKEN": "***"', encoded)

    def test_face_set_updates_detection_filter_env(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.mod.FACE_ENV = Path(tmpdir) / "face.env"
            args = Namespace(
                threshold=None,
                detector_threshold=0.88,
                min_face_size=64,
                min_blur=12.5,
                brightness_min=25.0,
                brightness_max=230.0,
                poll=None,
                poll_interval=None,
                ha_webhook=None,
                ha_token=None,
            )
            restart = self.mod.CommandResult(["restart"], 0, "started", "")

            with mock.patch.object(self.mod, "restart_service_one", return_value=restart):
                result = self.mod.face_set(args)

            env = self.mod.load_env(self.mod.FACE_ENV)

        self.assertTrue(result["ok"])
        self.assertEqual(env["FACE_DETECTOR_THRESHOLD"], "0.88")
        self.assertEqual(env["FACE_MIN_DETECTOR_CONFIDENCE"], "0.88")
        self.assertEqual(env["FACE_MIN_FACE_WIDTH"], "64")
        self.assertEqual(env["FACE_MIN_FACE_HEIGHT"], "64")
        self.assertEqual(env["FACE_MIN_BLUR_SCORE"], "12.5")
        self.assertEqual(env["FACE_MIN_BRIGHTNESS"], "25.0")
        self.assertEqual(env["FACE_MAX_BRIGHTNESS"], "230.0")

    def test_face_events_command_calls_local_face_api(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["timeout"] = timeout
            return FakeHttpResponse(b'{"ok":true,"events":[]}')

        args = self.mod.build_parser().parse_args(["face", "events", "--status", "unknown", "--limit", "3", "--json"])
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = self.mod.dispatch(args)

        self.assertTrue(result["ok"])
        self.assertEqual(captured["url"], "http://127.0.0.1:5000/api/faces/events?status=unknown&limit=3")

    def test_face_thumb_command_returns_base64_image(self):
        def fake_urlopen(request, timeout):
            return FakeHttpResponse(b"fake-jpeg", headers={"Content-Type": "image/jpeg"})

        args = self.mod.build_parser().parse_args(["face", "thumb", "--event-id", "event-1", "--json"])
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = self.mod.dispatch(args)

        self.assertTrue(result["ok"])
        self.assertEqual(result["event_id"], "event-1")
        self.assertEqual(result["mime"], "image/jpeg")
        self.assertEqual(result["image_base64"], "ZmFrZS1qcGVn")

    def test_face_annotate_command_posts_annotation_payload(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return FakeHttpResponse(b'{"ok":true,"results":[{"status":"applied"}]}')

        args = self.mod.build_parser().parse_args(
            [
                "face",
                "annotate",
                "--event-id",
                "event-1",
                "--action",
                "assign_existing",
                "--person",
                "Aidan",
                "--json",
            ]
        )
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = self.mod.dispatch(args)

        self.assertTrue(result["ok"])
        self.assertEqual(captured["url"], "http://127.0.0.1:5000/api/faces/annotations/apply")
        self.assertEqual(captured["body"]["items"][0]["event_id"], "event-1")
        self.assertEqual(captured["body"]["items"][0]["person"], "Aidan")

    def test_face_annotate_command_posts_false_positive_action(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return FakeHttpResponse(b'{"ok":true,"results":[{"status":"applied"}]}')

        args = self.mod.build_parser().parse_args(
            ["face", "annotate", "--event-id", "event-1", "--action", "mark_false_positive", "--json"]
        )
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = self.mod.dispatch(args)

        self.assertTrue(result["ok"])
        self.assertEqual(captured["body"]["items"][0], {"event_id": "event-1", "action": "mark_false_positive"})

    def test_face_announcement_show_and_set_call_local_face_api(self):
        captured = []

        def fake_urlopen(request, timeout):
            captured.append((request.full_url, request.get_method(), request.data))
            return FakeHttpResponse('{"ok":true,"config":{"known_spoken_text":"欢迎回来"}}'.encode("utf-8"))

        show_args = self.mod.build_parser().parse_args(["face", "announcement", "show", "--json"])
        set_args = self.mod.build_parser().parse_args(
            [
                "face",
                "announcement",
                "set",
                "--known-text",
                "欢迎回来",
                "--unknown-enabled",
                "0",
                "--unknown-text",
                "有人来了",
                "--json",
            ]
        )
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            show = self.mod.dispatch(show_args)
            changed = self.mod.dispatch(set_args)

        self.assertTrue(show["ok"])
        self.assertTrue(changed["ok"])
        self.assertEqual(captured[0][:2], ("http://127.0.0.1:5000/api/faces/announcement-config", "GET"))
        self.assertEqual(captured[1][:2], ("http://127.0.0.1:5000/api/faces/announcement-config", "POST"))
        self.assertEqual(
            json.loads(captured[1][2].decode("utf-8")),
            {"known_spoken_text": "欢迎回来", "unknown_spoken_enabled": False, "unknown_spoken_text": "有人来了"},
        )

    def test_face_person_announcement_set_posts_person_payload(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return FakeHttpResponse(b'{"ok":true,"person":"Aidan"}')

        args = self.mod.build_parser().parse_args(
            ["face", "person-announcement", "set", "--person", "Aidan", "--text", "欢迎回来，实验室已准备好", "--json"]
        )
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = self.mod.dispatch(args)

        self.assertTrue(result["ok"])
        self.assertEqual(captured["url"], "http://127.0.0.1:5000/api/faces/people/announcement")
        self.assertEqual(captured["body"], {"person": "Aidan", "greeting": "欢迎回来，实验室已准备好"})

    def test_face_api_unavailable_returns_json_payload(self):
        args = self.mod.build_parser().parse_args(["face", "people", "--json"])
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=OSError("offline")):
            result = self.mod.dispatch(args)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "face api unavailable")


class FakeHttpResponse:
    def __init__(self, body, headers=None):
        self.body = body
        self.headers = headers or {"Content-Type": "application/json"}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return self.body


if __name__ == "__main__":
    unittest.main()

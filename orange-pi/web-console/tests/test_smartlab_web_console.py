import importlib.util
import json
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "smartlab_web_console.py"


def load_module():
    spec = importlib.util.spec_from_file_location("smartlab_web_console", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SmartLabWebConsoleScaffoldTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_json_response_bytes_are_utf8_single_object(self):
        status, headers, body = self.mod.json_response({"ok": True, "message": "欢迎回来"})

        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(headers["Content-Length"], str(len(body)))
        self.assertIn("欢迎回来".encode("utf-8"), body)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload, {"ok": True, "message": "欢迎回来"})

    def test_error_response_shape_has_ok_false_and_code(self):
        status, headers, body = self.mod.error_response(
            "face api unavailable", code="face_unavailable", status=503
        )

        self.assertEqual(status, 503)
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(headers["Content-Length"], str(len(body)))
        self.assertEqual(
            json.loads(body.decode("utf-8")),
            {"ok": False, "error": "face api unavailable", "code": "face_unavailable"},
        )

    def test_console_config_defaults_to_orange_pi_ports(self):
        config = self.mod.ConsoleConfig()

        self.assertEqual(config.host, "0.0.0.0")
        self.assertEqual(config.port, 8080)
        self.assertEqual(config.face_api_base, "http://127.0.0.1:5000")
        self.assertEqual(config.ha_base, "http://127.0.0.1:8123")
        self.assertEqual(config.static_dir, self.mod.DEFAULT_STATIC_DIR)
        self.assertEqual(config.announcements_path, self.mod.DEFAULT_ANNOUNCEMENTS_PATH)

import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "smartlab_serial_gui.py"


def load_module():
    spec = importlib.util.spec_from_file_location("smartlab_serial_gui", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SerialGuiTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_build_wifi_set_parts_omits_empty_optional_fields(self):
        parts = self.mod.build_wifi_set_parts(
            ssid="RoboticLab",
            password="hidden",
            ip="192.168.10.50/24",
            gateway="",
            dns="192.168.10.1",
        )

        self.assertEqual(
            parts,
            [
                "wifi",
                "set",
                "--ssid",
                "RoboticLab",
                "--password",
                "hidden",
                "--ip",
                "192.168.10.50/24",
                "--dns",
                "192.168.10.1",
            ],
        )

    def test_default_face_api_points_to_orange_pi_hub(self):
        self.assertEqual(self.mod.DEFAULT_FACE_API_URL, "http://192.168.10.55:5000")

    def test_build_audio_set_parts_includes_capture_zero(self):
        parts = self.mod.build_audio_set_parts("130%", "", 0)

        self.assertEqual(parts, ["audio", "set", "--sink-volume", "130%", "--capture", "0"])

    def test_build_face_set_parts_includes_ha_webhook_and_poll_interval(self):
        parts = self.mod.build_face_set_parts(
            threshold="0.45",
            detector_threshold="0.88",
            min_face_size="64",
            min_blur="12.5",
            brightness_min="25",
            brightness_max="230",
            poll=True,
            ha_webhook="http://192.168.10.55:8123/api/webhook/face_detected",
            poll_interval="2.5",
        )

        self.assertEqual(
            parts,
            [
                "face",
                "set",
                "--threshold",
                "0.45",
                "--detector-threshold",
                "0.88",
                "--min-face-size",
                "64",
                "--min-blur",
                "12.5",
                "--brightness-min",
                "25",
                "--brightness-max",
                "230",
                "--poll",
                "1",
                "--poll-interval",
                "2.5",
                "--ha-webhook",
                "http://192.168.10.55:8123/api/webhook/face_detected",
            ],
        )

    def test_build_face_annotate_parts_omits_empty_person(self):
        parts = self.mod.build_face_annotate_parts("event-1", "keep_unknown", "")

        self.assertEqual(parts, ["face", "annotate", "--event-id", "event-1", "--action", "keep_unknown"])

    def test_build_face_annotate_parts_includes_person(self):
        parts = self.mod.build_face_annotate_parts("event-1", "assign_existing", "Aidan")

        self.assertEqual(parts, ["face", "annotate", "--event-id", "event-1", "--action", "assign_existing", "--person", "Aidan"])

    def test_build_announcement_set_parts_includes_text_and_unknown_toggle(self):
        parts = self.mod.build_announcement_set_parts("欢迎回来", False, "有人来了")

        self.assertEqual(
            parts,
            ["face", "announcement", "set", "--known-text", "欢迎回来", "--unknown-enabled", "0", "--unknown-text", "有人来了"],
        )

    def test_build_person_announcement_parts(self):
        parts = self.mod.build_person_announcement_parts("Aidan", "欢迎回来，实验室已准备好")

        self.assertEqual(parts, ["face", "person-announcement", "set", "--person", "Aidan", "--text", "欢迎回来，实验室已准备好"])

    def test_build_people_rows_formats_registered_people(self):
        rows = self.mod.build_people_rows(
            [
                {"name": "Aidan", "sample_count": 3, "greeting": "欢迎回来", "updated_at": "2026-05-28T12:00:00"},
                {"name": "", "sample_count": 1},
            ]
        )

        self.assertEqual(rows, [("Aidan", "3", "欢迎回来", "2026-05-28T12:00:00")])

    def test_build_direct_annotation_item_assigns_existing_person(self):
        item = self.mod.build_direct_annotation_item("event-1", "assign_existing", existing_person="Aidan", new_person="", greeting="欢迎回来")

        self.assertEqual(item, {"event_id": "event-1", "action": "assign_existing", "person": "Aidan", "greeting": "欢迎回来"})

    def test_build_direct_annotation_item_creates_new_person(self):
        item = self.mod.build_direct_annotation_item("event-1", "create_person", existing_person="Aidan", new_person="Bob", greeting="")

        self.assertEqual(item, {"event_id": "event-1", "action": "create_person", "person": "Bob"})

    def test_build_direct_annotation_item_requires_person_for_assignment(self):
        with self.assertRaises(ValueError):
            self.mod.build_direct_annotation_item("event-1", "assign_existing", existing_person="", new_person="", greeting="")

    def test_build_direct_annotation_item_marks_false_positive_without_person(self):
        item = self.mod.build_direct_annotation_item("event-1", "mark_false_positive", existing_person="", new_person="", greeting="")

        self.assertEqual(item, {"event_id": "event-1", "action": "mark_false_positive"})

    def test_face_channel_label_prefers_http_then_serial(self):
        self.assertEqual(self.mod.face_channel_label(http_available=True, serial_available=True), "HTTP")
        self.assertEqual(self.mod.face_channel_label(http_available=False, serial_available=True), "串口")
        self.assertEqual(self.mod.face_channel_label(http_available=False, serial_available=False), "离线")

    def test_board_http_support_maps_status_and_services_only(self):
        self.assertEqual(self.mod.board_http_command(["status"]), ("maintenance_status", []))
        self.assertEqual(self.mod.board_http_command(["service", "status", "all"]), ("service_status", ["all"]))
        self.assertEqual(self.mod.board_http_command(["service", "restart", "voice"]), ("service_restart", ["voice"]))
        self.assertIsNone(self.mod.board_http_command(["wifi", "restart"]))

    def test_summarize_status_includes_core_modules(self):
        summary = self.mod.summarize_status(
            {
                "wifi": {"ssid": "RoboticLab", "ip": "192.168.10.50/24", "gateway": "192.168.10.1"},
                "services": {
                    "face": {"running": True},
                    "audio": {"audio_init": True},
                    "voice": {"running": False},
                },
                "system": {"loadavg": "0.01 0.02 0.03"},
            }
        )

        self.assertIn("RoboticLab", summary)
        self.assertIn("192.168.10.50/24", summary)
        self.assertIn("face: running", summary)
        self.assertIn("voice: stopped", summary)

    def test_redact_command_parts_masks_password_argument(self):
        text = self.mod.redact_command_parts(["wifi", "set", "--ssid", "RoboticLab", "--password", "hidden"])

        self.assertIn("--password ***", text)
        self.assertNotIn("hidden", text)

    def test_redact_command_parts_masks_ha_token_argument(self):
        text = self.mod.redact_command_parts(["face", "set", "--ha-token", "secret"])

        self.assertIn("--ha-token ***", text)
        self.assertNotIn("secret", text)


if __name__ == "__main__":
    unittest.main()

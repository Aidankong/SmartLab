import unittest
from pathlib import Path


PACKAGE_PATH = Path(__file__).resolve().parents[1] / "packages" / "face_recognition.yaml"


class FaceRecognitionPackageTests(unittest.TestCase):
    def test_known_member_spoken_text_does_not_include_name(self):
        package = PACKAGE_PATH.read_text(encoding="utf-8")
        payload_line = next(
            line.strip()
            for line in package.splitlines()
            if '"kind":"face_known"' in line
        )

        self.assertIn(
            '"spoken_text":{{ trigger.json.spoken_text | default(trigger.json.greeting | default("欢迎回来")) | tojson }}',
            payload_line,
        )
        self.assertNotIn("trigger.json.name", payload_line.split('"spoken_text":', 1)[1])

    def test_known_member_spoken_text_prefers_face_payload(self):
        package = PACKAGE_PATH.read_text(encoding="utf-8")
        payload_line = next(
            line.strip()
            for line in package.splitlines()
            if '"kind":"face_known"' in line
        )

        self.assertIn('trigger.json.spoken_text | default(trigger.json.greeting | default("欢迎回来"))', payload_line)

    def test_unknown_tts_obeys_announce_switch(self):
        package = PACKAGE_PATH.read_text(encoding="utf-8")

        self.assertIn("{{ trigger.json.announce | default(true) }}", package)
        self.assertIn('"spoken_text":{{ trigger.json.spoken_text | default("注意，检测到陌生人进入实验室") | tojson }}', package)


if __name__ == "__main__":
    unittest.main()

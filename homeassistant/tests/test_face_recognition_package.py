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
            '"spoken_text":{{ trigger.json.greeting | default("欢迎回来") | tojson }}',
            payload_line,
        )
        self.assertNotIn("trigger.json.name", payload_line.split('"spoken_text":', 1)[1])


if __name__ == "__main__":
    unittest.main()

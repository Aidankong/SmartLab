import unittest
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "start.sh"
SERVICE_PATH = Path(__file__).resolve().parents[1] / "smartlab-voice.service"


class WyomingStartScriptTests(unittest.TestCase):
    def test_wake_word_defaults_to_hey_jarvis(self):
        text = SCRIPT_PATH.read_text(encoding="utf-8")

        self.assertIn('WAKE_WORD_NAME="${WAKE_WORD_NAME:-hey_jarvis}"', text)
        self.assertIn('--wake-word-name "${WAKE_WORD_NAME}"', text)
        self.assertNotIn('--wake-word-name "friday"', text)

    def test_systemd_unit_sets_hey_jarvis_wake_word(self):
        text = SERVICE_PATH.read_text(encoding="utf-8")

        self.assertIn("Environment=WAKE_WORD_NAME=hey_jarvis", text)


if __name__ == "__main__":
    unittest.main()

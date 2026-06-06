import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "rk1126b" / "wyoming-satellite" / "S93smartlab-voice"
SETUP_PATH = REPO_ROOT / "rk1126b" / "setup.sh"


class SmartLabVoiceInitScriptTests(unittest.TestCase):
    def test_buildroot_voice_init_script_starts_mqtt_audio_bridge(self):
        self.assertTrue(SCRIPT_PATH.exists(), "Buildroot voice init script is missing")

        script = SCRIPT_PATH.read_text(encoding="utf-8")

        self.assertIn("ENV_FILE=\"${SMARTLAB_VOICE_ENV:-/etc/smartlab/voice.env}\"", script)
        self.assertIn("PID_FILE=\"${SMARTLAB_VOICE_PID:-/tmp/smartlab-voice.pid}\"", script)
        self.assertIn("LOG_FILE=\"${SMARTLAB_VOICE_LOG:-/tmp/smartlab-voice.log}\"", script)
        self.assertIn("nohup \"$START_SCRIPT\"", script)
        self.assertIn("status)", script)
        self.assertNotIn("pgrep -f", script)

    def test_setup_installs_buildroot_voice_init_script_when_systemd_is_missing(self):
        setup = SETUP_PATH.read_text(encoding="utf-8")

        self.assertIn('"${VOICE_DIR}/S93smartlab-voice"', setup)
        self.assertIn("/etc/init.d/S93smartlab-voice", setup)
        self.assertIn("chmod 755 /etc/init.d/S93smartlab-voice", setup)


if __name__ == "__main__":
    unittest.main()

import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]


class SmartLabFaceInitScriptTests(unittest.TestCase):
    def test_buildroot_face_init_script_uses_env_pid_file_and_no_pgrep(self):
        script = (
            REPO_ROOT / "rk1126b" / "face-recognition" / "S92smartlab-face"
        ).read_text(encoding="utf-8")

        self.assertIn("ENV_FILE=\"${SMARTLAB_FACE_ENV:-/etc/smartlab/face.env}\"", script)
        self.assertIn("PID_FILE=\"${SMARTLAB_FACE_PID:-/tmp/smartlab-face.pid}\"", script)
        self.assertIn(". \"$ENV_FILE\"", script)
        self.assertIn("nohup python3 -u \"$FACE_SCRIPT\"", script)
        self.assertIn("status)", script)
        self.assertNotIn("pgrep -f", script)

    def test_setup_installs_buildroot_face_init_script_when_systemd_is_missing(self):
        setup = (REPO_ROOT / "rk1126b" / "setup.sh").read_text(encoding="utf-8")

        self.assertIn('"${FACE_DIR}/S92smartlab-face"', setup)
        self.assertIn("/etc/init.d/S92smartlab-face", setup)
        self.assertIn("chmod 755 /etc/init.d/S92smartlab-face", setup)


if __name__ == "__main__":
    unittest.main()

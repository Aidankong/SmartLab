import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "smartlab_serial_console.py"


def load_module():
    spec = importlib.util.spec_from_file_location("smartlab_serial_console", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SerialConsoleTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_extract_json_object_from_shell_output(self):
        output = "\r\nroot@ATK:/# smartlabctl status --json\r\n{\"ok\": true, \"wifi\": {\"ssid\": \"RoboticLab\"}}\r\nroot@ATK:/# "

        parsed = self.mod.extract_json_object(output)

        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["wifi"]["ssid"], "RoboticLab")

    def test_login_prompt_requires_manual_login(self):
        with self.assertRaises(self.mod.LoginRequiredError):
            self.mod.check_shell_ready("ATK-DLRV1126B login: ")

    def test_build_command_adds_json_flag(self):
        command = self.mod.build_board_command(["service", "status", "all"])

        self.assertEqual(command, "smartlabctl service status all --json")

    def test_open_serial_connection_wraps_driver_errors(self):
        class FailingSerialModule:
            @staticmethod
            def Serial(*_args, **_kwargs):
                raise OSError("port missing")

        with self.assertRaises(self.mod.SerialConsoleError):
            self.mod.open_serial_connection(FailingSerialModule, "COM7", 1500000, 0.2)

    def test_default_command_timeout_allows_slow_bluetooth_reconnects(self):
        shell = self.mod.SerialShell()

        self.assertEqual(shell.command_timeout, 45)


if __name__ == "__main__":
    unittest.main()

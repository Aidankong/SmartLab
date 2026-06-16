import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "deploy_lab_light_esphome.py"


def load_module():
    spec = importlib.util.spec_from_file_location("deploy_lab_light_esphome", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DeployLabLightEsphomeTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_secret_report_names_placeholder_keys_without_printing_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            secrets_path = Path(temp_dir) / "secrets.yaml"
            secrets_path.write_text(
                "\n".join(
                    [
                        'wifi_ssid: "ASUS_2.4"',
                        'wifi_password: "CHANGE_ME"',
                        'lab_light_api_key: "BASE64_32_BYTE_KEY"',
                        'lab_light_ota_password: "ota-secret"',
                        'lab_light_fallback_ap_password: "fallback-secret"',
                    ]
                ),
                encoding="utf-8",
            )

            status = self.mod.inspect_secrets(secrets_path)
            report = self.mod.format_secret_report(status)

        self.assertIn("wifi_password", report)
        self.assertIn("lab_light_api_key", report)
        self.assertNotIn("CHANGE_ME", report)
        self.assertNotIn("BASE64_32_BYTE_KEY", report)
        self.assertNotIn("ota-secret", report)
        self.assertNotIn("fallback-secret", report)

    def test_valid_secret_report_does_not_print_secret_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            secrets_path = Path(temp_dir) / "secrets.yaml"
            secrets_path.write_text(
                "\n".join(
                    [
                        'wifi_ssid: "ASUS_2.4"',
                        'wifi_password: "real-wifi-password"',
                        'lab_light_api_key: "real-api-key"',
                        'lab_light_ota_password: "real-ota-password"',
                        'lab_light_fallback_ap_password: "real-fallback-password"',
                    ]
                ),
                encoding="utf-8",
            )

            status = self.mod.inspect_secrets(secrets_path)
            report = self.mod.format_secret_report(status)

        self.assertTrue(status.ready)
        self.assertIn("ready", report)
        self.assertNotIn("real-wifi-password", report)
        self.assertNotIn("real-api-key", report)
        self.assertNotIn("real-ota-password", report)
        self.assertNotIn("real-fallback-password", report)

    def test_upload_command_targets_com5_and_config_path(self):
        config_path = Path("esphome") / "lab-light-switch.yaml"

        command = self.mod.build_esphome_command("upload", config_path, device="COM5")

        self.assertEqual(
            command,
            [
                sys.executable,
                "-m",
                "esphome",
                "upload",
                str(config_path),
                "--device",
                "COM5",
            ],
        )

    def test_upload_subcommand_accepts_device_after_subcommand(self):
        args = self.mod.build_parser().parse_args(["upload", "--device", "COM5"])

        self.assertEqual(args.command, "upload")
        self.assertEqual(args.device, "COM5")

    def test_inspect_api_report_lists_device_and_entities_without_keys(self):
        report = self.mod.format_api_report(
            {
                "name": "smartlab-lab-light",
                "friendly_name": "Lab Light",
                "mac_address": "aa:bb:cc:dd:ee:ff",
            },
            [
                {"type": "SwitchInfo", "name": "Lab Light"},
                {"type": "SensorInfo", "name": "Lab Light WiFi Signal"},
            ],
        )

        self.assertIn("smartlab-lab-light", report)
        self.assertIn("SwitchInfo: Lab Light", report)
        self.assertNotIn("lab_light_api_key", report)
        self.assertNotIn("real-api-key", report)

    def test_inspect_api_subcommand_accepts_host_and_port(self):
        args = self.mod.build_parser().parse_args(["inspect-api", "--host", "192.168.50.60", "--port", "6053"])

        self.assertEqual(args.command, "inspect-api")
        self.assertEqual(args.host, "192.168.50.60")
        self.assertEqual(args.port, 6053)

    def test_upload_compiles_before_uploading(self):
        calls = []

        def fake_run_command(command):
            calls.append(command)
            return 0

        self.mod.run_command = fake_run_command
        self.mod.inspect_secrets = lambda path: self.mod.SecretStatus(path)
        args = self.mod.build_parser().parse_args(["--config", "node.yaml", "upload", "--device", "COM6"])

        result = self.mod.command_esphome(args, "upload")

        self.assertEqual(result, 0)
        self.assertEqual(calls[0][2], "esphome")
        self.assertEqual(calls[0][3], "compile")
        self.assertEqual(calls[1][3], "upload")
        self.assertIn("COM6", calls[1])


if __name__ == "__main__":
    unittest.main()

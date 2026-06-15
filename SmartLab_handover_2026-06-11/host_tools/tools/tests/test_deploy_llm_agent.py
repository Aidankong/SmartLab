import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "deploy_llm_agent.py"
SERVICE_PATH = Path(__file__).resolve().parents[2] / "services" / "llm_agent" / "smartlab-llm-agent.service"


def load_module():
    spec = importlib.util.spec_from_file_location("deploy_llm_agent", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DeployLlmAgentTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_upload_manifest_includes_agent_package_without_tests(self):
        files = {remote for _local, remote in self.mod.iter_upload_files(Path("/repo"))}

        self.assertIn("services/__init__.py", files)
        self.assertIn("services/llm_agent/__main__.py", files)
        self.assertIn("services/llm_agent/http_api.py", files)
        self.assertNotIn("services/tests/test_llm_agent.py", files)

    def test_default_env_omits_home_assistant_token(self):
        text = self.mod.render_default_env()

        self.assertIn("SMARTLAB_OLLAMA_URL=http://127.0.0.1:11434", text)
        self.assertIn("SMARTLAB_AGENT_PORT=8765", text)
        self.assertIn("SMARTLAB_LOCATION_NAME=苏州昆山", text)
        self.assertIn("SMARTLAB_WEATHER_PROVIDER=openmeteo", text)
        self.assertIn("SMARTLAB_ASR_MODEL=/opt/smartlab-models/faster-whisper-base", text)
        self.assertIn("SMARTLAB_ASR_LOCAL_FILES_ONLY=1", text)
        self.assertNotIn("SMARTLAB_HA_TOKEN=", text)

    def test_post_upload_commands_install_service_and_restart(self):
        commands = "\n".join(self.mod.build_post_upload_commands())

        self.assertIn("/etc/systemd/system/smartlab-llm-agent.service", commands)
        self.assertIn("systemctl enable --now smartlab-llm-agent", commands)
        self.assertIn("systemctl restart smartlab-llm-agent", commands)

    def test_systemd_unit_runs_http_server_from_opt(self):
        text = SERVICE_PATH.read_text(encoding="utf-8")

        self.assertIn("WorkingDirectory=/opt/smartlab-llm-agent", text)
        self.assertIn("EnvironmentFile=-/etc/smartlab/llm-agent.env", text)
        self.assertIn("Environment=PYTHONDONTWRITEBYTECODE=1", text)
        self.assertIn("python3 -m services.llm_agent --serve", text)
        self.assertIn("--host 0.0.0.0 --port 8765", text)
        self.assertNotIn("--no-asr", text)


if __name__ == "__main__":
    unittest.main()

import base64
import json
import unittest

from services.llm_agent.agent import AgentResult
from services.llm_agent.asr import AsrUnavailable
from services.llm_agent.http_api import AgentHttpService


class FakeAgent:
    def __init__(self):
        self.calls = []

    def handle_text(self, text, speak=True):
        self.calls.append((text, speak))
        return AgentResult(
            success=True,
            spoken_text=f"收到：{text}",
            tool="chat",
            arguments={"source": "test"},
            tool_result={"tts": {"success": speak}},
        )

    def welcome_person(self, name, is_known=True, speak=True):
        self.calls.append(("welcome", name, is_known, speak))
        return AgentResult(
            success=True,
            spoken_text=f"welcome {name}",
            tool="face_welcome",
            arguments={"name": name, "is_known": is_known},
            tool_result={"tts": {"success": speak}},
        )

    def say_text(self, text, speak=True, kind="wake_ack"):
        self.calls.append(("say", text, speak, kind))
        return AgentResult(
            success=True,
            spoken_text=text,
            tool="say",
            arguments={"kind": kind},
            tool_result={"tts": {"success": speak}},
        )


class FakeTranscriber:
    def __init__(self):
        self.calls = []

    def transcribe_wav_bytes(self, audio_bytes):
        self.calls.append(audio_bytes)
        return "打开实验室灯"


class BrokenTranscriber:
    is_ready = False
    last_error = "faster-whisper is not installed"

    def transcribe_wav_bytes(self, _audio_bytes):
        raise AsrUnavailable(self.last_error)


class AgentHttpServiceTests(unittest.TestCase):
    def test_health_reports_ready(self):
        service = AgentHttpService(FakeAgent(), transcriber=FakeTranscriber())

        status, payload = service.handle_json("GET", "/api/health", b"")

        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["service"], "smartlab-llm-agent")
        self.assertTrue(payload["asr_enabled"])

    def test_text_endpoint_runs_agent_without_tts_when_requested(self):
        agent = FakeAgent()
        service = AgentHttpService(agent, transcriber=FakeTranscriber())

        status, payload = service.handle_json(
            "POST",
            "/api/text",
            json.dumps({"text": "你好", "speak": False}).encode("utf-8"),
        )

        self.assertEqual(status, 200)
        self.assertTrue(payload["success"])
        self.assertEqual(payload["spoken_text"], "收到：你好")
        self.assertEqual(agent.calls, [("你好", False)])

    def test_audio_endpoint_decodes_audio_and_runs_agent(self):
        agent = FakeAgent()
        transcriber = FakeTranscriber()
        service = AgentHttpService(agent, transcriber=transcriber)
        audio_bytes = b"RIFFfake-wav"

        status, payload = service.handle_json(
            "POST",
            "/api/audio",
            json.dumps({"audio_base64": base64.b64encode(audio_bytes).decode("ascii")}).encode("utf-8"),
        )

        self.assertEqual(status, 200)
        self.assertTrue(payload["success"])
        self.assertEqual(payload["transcript"], "打开实验室灯")
        self.assertEqual(transcriber.calls, [audio_bytes])
        self.assertEqual(agent.calls, [("打开实验室灯", True)])

    def test_transcribe_endpoint_decodes_audio_without_running_agent(self):
        agent = FakeAgent()
        transcriber = FakeTranscriber()
        service = AgentHttpService(agent, transcriber=transcriber)
        audio_bytes = b"RIFFwake"

        status, payload = service.handle_json(
            "POST",
            "/api/transcribe",
            json.dumps({"audio_base64": base64.b64encode(audio_bytes).decode("ascii")}).encode("utf-8"),
        )

        self.assertEqual(status, 200)
        self.assertTrue(payload["success"])
        self.assertEqual(payload["transcript"], "打开实验室灯")
        self.assertEqual(transcriber.calls, [audio_bytes])
        self.assertEqual(agent.calls, [])

    def test_transcribe_endpoint_reports_empty_transcript(self):
        class EmptyTranscriber:
            def transcribe_wav_bytes(self, audio_bytes):
                return ""

        service = AgentHttpService(FakeAgent(), transcriber=EmptyTranscriber())

        status, payload = service.handle_json(
            "POST",
            "/api/transcribe",
            json.dumps({"audio_base64": base64.b64encode(b"wav").decode("ascii")}).encode("utf-8"),
        )

        self.assertEqual(status, 422)
        self.assertFalse(payload["success"])
        self.assertEqual(payload["transcript"], "")

    def test_audio_endpoint_reports_missing_asr(self):
        service = AgentHttpService(FakeAgent(), transcriber=None)

        status, payload = service.handle_json(
            "POST",
            "/api/audio",
            json.dumps({"audio_base64": base64.b64encode(b"wav").decode("ascii")}).encode("utf-8"),
        )

        self.assertEqual(status, 503)
        self.assertFalse(payload["success"])
        self.assertIn("ASR", payload["error"])

    def test_audio_endpoint_reports_unavailable_asr_dependency(self):
        service = AgentHttpService(FakeAgent(), transcriber=BrokenTranscriber())

        status, payload = service.handle_json(
            "POST",
            "/api/audio",
            json.dumps({"audio_base64": base64.b64encode(b"wav").decode("ascii")}).encode("utf-8"),
        )

        self.assertEqual(status, 503)
        self.assertFalse(payload["success"])
        self.assertIn("faster-whisper", payload["error"])

    def test_say_endpoint_publishes_wake_ack(self):
        agent = FakeAgent()
        service = AgentHttpService(agent, transcriber=None)

        status, payload = service.handle_json(
            "POST",
            "/api/say",
            json.dumps({"text": "你好主人", "kind": "wake_ack"}).encode("utf-8"),
        )

        self.assertEqual(status, 200)
        self.assertTrue(payload["success"])
        self.assertEqual(payload["tool"], "say")
        self.assertEqual(payload["spoken_text"], "你好主人")
        self.assertEqual(agent.calls, [("say", "你好主人", True, "wake_ack")])

    def test_welcome_endpoint_generates_face_greeting(self):
        agent = FakeAgent()
        service = AgentHttpService(agent, transcriber=None)

        status, payload = service.handle_json(
            "POST",
            "/api/welcome",
            json.dumps({"name": "Aidan", "is_known": True, "speak": False}).encode("utf-8"),
        )

        self.assertEqual(status, 200)
        self.assertTrue(payload["success"])
        self.assertEqual(payload["tool"], "face_welcome")
        self.assertEqual(payload["spoken_text"], "welcome Aidan")
        self.assertEqual(agent.calls, [("welcome", "Aidan", True, False)])

    def test_bad_json_returns_400(self):
        service = AgentHttpService(FakeAgent(), transcriber=FakeTranscriber())

        status, payload = service.handle_json("POST", "/api/text", b"{not-json")

        self.assertEqual(status, 400)
        self.assertFalse(payload["success"])


if __name__ == "__main__":
    unittest.main()

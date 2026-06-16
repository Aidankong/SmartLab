import json
import unittest
from urllib.error import HTTPError

from services.llm_agent.agent import SmartLabAgent, build_router_prompt, parse_model_json
from services.llm_agent.config import AgentConfig
from services.llm_agent.ha_client import HomeAssistantClient


class FakeLlm:
    def __init__(self, json_result, text_result="随时待命"):
        self.json_result = json_result
        self.text_result = text_result
        self.prompts = []

    def generate_json(self, prompt):
        self.prompts.append(prompt)
        return self.json_result

    def generate_text(self, prompt):
        self.prompts.append(prompt)
        return self.text_result


class FakeHa:
    def __init__(self):
        self.calls = []
        self.states = {}

    def call_service(self, domain, service, entity_id, data=None):
        self.calls.append((domain, service, entity_id, data or {}))
        return {"success": True, "message": "ok"}

    def get_state(self, entity_id):
        self.calls.append(("state", "get", entity_id, {}))
        return self.states.get(entity_id, {"success": True, "state": "on"})


class FakeTts:
    def __init__(self):
        self.messages = []

    def publish(self, spoken_text, kind="llm_response", name="llm_agent"):
        self.messages.append({"kind": kind, "name": name, "spoken_text": spoken_text})
        return {"success": True}


class FakeResponse:
    def __init__(self, status=200, body=b"[]"):
        self.status = status
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return self._body


class SmartLabAgentTests(unittest.TestCase):
    def test_parse_model_json_allows_markdown_wrapped_json(self):
        parsed = parse_model_json('```json\n{"tool":"query_state","arguments":{"room":"lab"}}\n```')

        self.assertEqual(parsed["tool"], "query_state")
        self.assertEqual(parsed["arguments"]["room"], "lab")

    def test_light_on_uses_whitelisted_ha_entity_and_publishes_tts(self):
        llm = FakeLlm({"tool": "light_control", "arguments": {"room": "实验室", "state": "on"}})
        ha = FakeHa()
        tts = FakeTts()
        agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=ha, tts=tts)

        result = agent.handle_text("打开实验室灯")

        self.assertTrue(result.success)
        self.assertEqual(ha.calls, [("switch", "turn_on", "switch.lab_light", {})])
        self.assertEqual(tts.messages[0]["spoken_text"], "好的，实验室灯已打开")

    def test_explicit_light_commands_bypass_llm_router(self):
        llm = FakeLlm({"tool": "chat", "arguments": {"response": "not used"}})
        ha = FakeHa()
        agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=ha, tts=FakeTts())

        on_result = agent.handle_text("开灯", speak=False)
        off_result = agent.handle_text("关灯", speak=False)

        self.assertTrue(on_result.success)
        self.assertTrue(off_result.success)
        self.assertEqual(
            ha.calls,
            [
                ("switch", "turn_on", "switch.lab_light", {}),
                ("switch", "turn_off", "switch.lab_light", {}),
            ],
        )
        self.assertEqual(llm.prompts, [])

    def test_webhook_light_control_reports_unverified_command_sent(self):
        class WebhookHa(FakeHa):
            def call_service(self, domain, service, entity_id, data=None):
                self.calls.append((domain, service, entity_id, data or {}))
                return {"success": True, "auth": "webhook", "webhook_id": "smartlab_light_on"}

        agent = SmartLabAgent(AgentConfig(), llm=FakeLlm({"tool": "chat"}), ha_client=WebhookHa(), tts=FakeTts())

        result = agent.handle_text("开灯", speak=False)

        self.assertTrue(result.success)
        self.assertEqual(result.spoken_text, "好的，开灯命令已发送，状态还未确认。")

    def test_rest_light_control_confirms_state_after_service_call(self):
        class RestHa(FakeHa):
            def call_service(self, domain, service, entity_id, data=None):
                self.calls.append((domain, service, entity_id, data or {}))
                return {"success": True, "status": 200, "data": []}

        ha = RestHa()
        ha.states["switch.lab_light"] = {"success": True, "state": "on"}
        agent = SmartLabAgent(AgentConfig(), llm=FakeLlm({"tool": "chat"}), ha_client=ha, tts=FakeTts())

        result = agent.handle_text("开灯", speak=False)

        self.assertTrue(result.success)
        self.assertEqual(result.spoken_text, "好的，实验室灯已打开")
        self.assertEqual(
            ha.calls,
            [
                ("switch", "turn_on", "switch.lab_light", {}),
                ("state", "get", "switch.lab_light", {}),
            ],
        )
        self.assertEqual(result.tool_result["state_check"]["state"], "on")

    def test_rest_light_control_reports_unavailable_after_service_call(self):
        class RestHa(FakeHa):
            def call_service(self, domain, service, entity_id, data=None):
                self.calls.append((domain, service, entity_id, data or {}))
                return {"success": True, "status": 200, "data": []}

        ha = RestHa()
        ha.states["switch.lab_light"] = {"success": True, "state": "unavailable"}
        agent = SmartLabAgent(AgentConfig(), llm=FakeLlm({"tool": "chat"}), ha_client=ha, tts=FakeTts())

        result = agent.handle_text("开灯", speak=False)

        self.assertFalse(result.success)
        self.assertEqual(result.spoken_text, "开灯命令已发送，但 HA 显示实验室灯当前离线。")

    def test_rest_light_control_waits_for_delayed_state_update(self):
        class DelayedRestHa(FakeHa):
            def __init__(self):
                super().__init__()
                self.state_sequence = ["on", "off"]

            def call_service(self, domain, service, entity_id, data=None):
                self.calls.append((domain, service, entity_id, data or {}))
                return {"success": True, "status": 200, "data": []}

            def get_state(self, entity_id):
                self.calls.append(("state", "get", entity_id, {}))
                return {"success": True, "state": self.state_sequence.pop(0)}

        ha = DelayedRestHa()
        agent = SmartLabAgent(AgentConfig(), llm=FakeLlm({"tool": "chat"}), ha_client=ha, tts=FakeTts())

        result = agent.handle_text("关灯", speak=False)

        self.assertTrue(result.success)
        self.assertEqual(result.spoken_text, "好的，实验室灯已关闭")
        self.assertEqual(ha.calls.count(("state", "get", "switch.lab_light", {})), 2)

    def test_query_state_reports_unavailable_as_offline(self):
        ha = FakeHa()
        ha.states["switch.lab_light"] = {"success": True, "state": "unavailable"}
        agent = SmartLabAgent(AgentConfig(), llm=FakeLlm({"tool": "query_state", "arguments": {"room": "实验室"}}), ha_client=ha, tts=FakeTts())

        result = agent.handle_text("查询实验室灯状态", speak=False)

        self.assertTrue(result.success)
        self.assertEqual(result.spoken_text, "实验室灯现在是离线状态。")

    def test_unknown_room_is_rejected_before_ha_call(self):
        llm = FakeLlm({"tool": "light_control", "arguments": {"room": "卧室", "state": "on"}})
        ha = FakeHa()
        tts = FakeTts()
        agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=ha, tts=tts)

        result = agent.handle_text("打开卧室灯")

        self.assertFalse(result.success)
        self.assertEqual(ha.calls, [])
        self.assertIn("没有授权控制", result.spoken_text)

    def test_door_or_arm_tools_are_blocked(self):
        llm = FakeLlm({"tool": "open_door", "arguments": {"door": "lab"}})
        ha = FakeHa()
        agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=ha, tts=FakeTts())

        result = agent.handle_text("开门")

        self.assertFalse(result.success)
        self.assertEqual(ha.calls, [])
        self.assertIn("安全审批", result.spoken_text)

    def test_none_tool_from_model_falls_back_to_chat(self):
        llm = FakeLlm({"tool": "none", "arguments": {"response": "pong"}})
        ha = FakeHa()
        tts = FakeTts()
        agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=ha, tts=tts)

        result = agent.handle_text("ping")

        self.assertTrue(result.success)
        self.assertEqual(result.tool, "chat")
        self.assertEqual(result.spoken_text, "pong")
        self.assertEqual(ha.calls, [])
        self.assertEqual(tts.messages[0]["spoken_text"], "pong")

    def test_friday_chat_prompt_is_used_for_open_chat(self):
        llm = FakeLlm({"tool": "chat", "arguments": {}}, text_result="我是 Friday，随时待命。")
        agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=FakeHa(), tts=FakeTts())

        result = agent.handle_text("Friday 你是谁", speak=False)

        self.assertTrue(result.success)
        self.assertEqual(result.tool, "chat")
        self.assertEqual(result.spoken_text, "我是 Friday，随时待命。")
        self.assertIn("你是 Friday", llm.prompts[-1])
        self.assertNotIn("你是 SmartLab 的本地语音助手", llm.prompts[-1])

    def test_placeholder_chat_response_is_regenerated(self):
        llm = FakeLlm({"tool": "chat", "arguments": {"response": "简短中文回复"}}, text_result="这里是 Friday 的实验室。")
        agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=FakeHa(), tts=FakeTts())

        result = agent.handle_text("介绍一下实验室", speak=False)

        self.assertTrue(result.success)
        self.assertEqual(result.tool, "chat")
        self.assertEqual(result.spoken_text, "这里是 Friday 的实验室。")
        self.assertIn("用户：介绍一下实验室", llm.prompts[-1])

    def test_lab_intro_phrases_do_not_query_home_assistant(self):
        for phrase in ["介绍一下实验室", "接收一下实验室"]:
            with self.subTest(phrase=phrase):
                llm = FakeLlm({"tool": "query_state", "arguments": {"room": "实验室"}}, text_result="这里是 Friday 的实验室。")
                ha = FakeHa()
                agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=ha, tts=FakeTts())

                result = agent.handle_text(phrase, speak=False)

                self.assertTrue(result.success)
                self.assertEqual(result.tool, "chat")
                self.assertEqual(result.spoken_text, "这里是 Friday 的实验室。")
                self.assertEqual(ha.calls, [])

    def test_explicit_light_state_query_still_uses_home_assistant(self):
        llm = FakeLlm({"tool": "query_state", "arguments": {"room": "实验室"}})
        ha = FakeHa()
        agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=ha, tts=FakeTts())

        result = agent.handle_text("查询实验室灯状态", speak=False)

        self.assertTrue(result.success)
        self.assertEqual(result.tool, "query_state")
        self.assertEqual(ha.calls, [("state", "get", "switch.lab_light", {})])

    def test_explicit_light_state_query_bypasses_llm_router(self):
        llm = FakeLlm({"tool": "chat", "arguments": {"response": "not a state query"}})
        ha = FakeHa()
        agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=ha, tts=FakeTts())

        result = agent.handle_text("现在实验室灯是开着的吗", speak=False)

        self.assertTrue(result.success)
        self.assertEqual(result.tool, "query_state")
        self.assertEqual(llm.prompts, [])
        self.assertEqual(ha.calls, [("state", "get", "switch.lab_light", {})])

    def test_router_prompt_names_friday_and_keeps_lab_intro_as_chat(self):
        prompt = build_router_prompt("介绍一下实验室", AgentConfig().light_entities)

        self.assertIn("Friday", prompt)
        self.assertIn("介绍实验室", prompt)
        self.assertIn("chat", prompt)

    def test_welcome_person_generates_short_face_greeting(self):
        llm = FakeLlm({"tool": "chat"}, text_result="welcome back")
        tts = FakeTts()
        agent = SmartLabAgent(AgentConfig(), llm=llm, ha_client=FakeHa(), tts=tts)

        result = agent.welcome_person("Aidan", is_known=True, speak=True)

        self.assertTrue(result.success)
        self.assertEqual(result.tool, "face_welcome")
        self.assertEqual(result.arguments, {"name": "Aidan", "is_known": True})
        self.assertEqual(result.spoken_text, "welcome back")
        self.assertIn("welcome sentence", llm.prompts[0])
        self.assertEqual(tts.messages[0]["kind"], "face_known")
        self.assertEqual(tts.messages[0]["name"], "Aidan")

    def test_say_text_publishes_wake_ack(self):
        tts = FakeTts()
        agent = SmartLabAgent(AgentConfig(), llm=FakeLlm({"tool": "chat"}), ha_client=FakeHa(), tts=tts)

        result = agent.say_text("你好主人", speak=True, kind="wake_ack")

        self.assertTrue(result.success)
        self.assertEqual(result.tool, "say")
        self.assertEqual(result.spoken_text, "你好主人")
        self.assertEqual(tts.messages[0]["kind"], "wake_ack")
        self.assertEqual(tts.messages[0]["name"], "friday")


class HomeAssistantClientTests(unittest.TestCase):
    def test_call_service_posts_expected_endpoint_and_payload(self):
        captured = {}

        def fake_urlopen(request, timeout=0):
            captured["url"] = request.full_url
            captured["headers"] = dict(request.header_items())
            captured["body"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResponse()

        client = HomeAssistantClient(
            base_url="http://ha.local:8123",
            token="abc123",
            urlopen=fake_urlopen,
        )

        result = client.call_service("switch", "turn_on", "switch.lab_light")

        self.assertTrue(result["success"])
        self.assertEqual(captured["url"], "http://ha.local:8123/api/services/switch/turn_on")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer abc123")
        self.assertEqual(captured["body"], {"entity_id": "switch.lab_light"})

    def test_call_service_reports_http_errors(self):
        def fake_urlopen(_request, timeout=0):
            raise HTTPError("http://ha.local:8123", 401, "Unauthorized", hdrs=None, fp=None)

        client = HomeAssistantClient(
            base_url="http://ha.local:8123",
            token="bad-token",
            urlopen=fake_urlopen,
        )

        result = client.call_service("switch", "turn_on", "switch.lab_light")

        self.assertFalse(result["success"])
        self.assertIn("401", result["error"])

    def test_call_service_uses_webhook_fallback_without_token(self):
        captured = {}

        def fake_urlopen(request, timeout=0):
            captured["url"] = request.full_url
            captured["body"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResponse(status=200, body=b"ok")

        client = HomeAssistantClient(
            base_url="http://ha.local:8123",
            token="",
            light_webhooks={
                "switch.lab_light:on": "smartlab_light_on",
                "switch.lab_light:off": "smartlab_light_off",
            },
            urlopen=fake_urlopen,
        )

        result = client.call_service("switch", "turn_on", "switch.lab_light")

        self.assertTrue(result["success"])
        self.assertEqual(captured["url"], "http://ha.local:8123/api/webhook/smartlab_light_on")
        self.assertEqual(
            captured["body"],
            {"domain": "switch", "service": "turn_on", "entity_id": "switch.lab_light"},
        )


if __name__ == "__main__":
    unittest.main()

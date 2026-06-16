import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from services.llm_agent.agent import SmartLabAgent, build_router_prompt
from services.llm_agent.config import AgentConfig
from services.llm_agent.weather import OpenMeteoWeatherClient, describe_weather_code


class FakeLlm:
    def __init__(self, json_result):
        self.json_result = json_result
        self.prompts = []

    def generate_json(self, prompt):
        self.prompts.append(prompt)
        return self.json_result

    def generate_text(self, prompt):
        self.prompts.append(prompt)
        return "不应该走普通聊天"


class FakeWeather:
    def __init__(self, result):
        self.result = result
        self.calls = 0

    def get_current_weather(self):
        self.calls += 1
        return dict(self.result)


class FakeTts:
    def __init__(self):
        self.messages = []

    def publish(self, spoken_text, kind="llm_response", name="llm_agent"):
        self.messages.append({"spoken_text": spoken_text, "kind": kind, "name": name})
        return {"success": True}


class FakeResponse:
    def __init__(self, body):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return self._body


class WeatherToolTests(unittest.TestCase):
    def test_config_defaults_to_suzhou_kunshan_location(self):
        config = AgentConfig()

        self.assertEqual(config.lab_location_name, "苏州昆山")
        self.assertAlmostEqual(config.lab_latitude, 31.37762)
        self.assertAlmostEqual(config.lab_longitude, 120.95431)
        self.assertEqual(config.lab_timezone, "Asia/Shanghai")
        self.assertEqual(config.weather_provider, "openmeteo")

    def test_config_allows_location_env_override(self):
        with patch.dict(
            "os.environ",
            {
                "SMARTLAB_LOCATION_NAME": "测试地点",
                "SMARTLAB_LATITUDE": "30.1",
                "SMARTLAB_LONGITUDE": "121.2",
                "SMARTLAB_TIMEZONE": "Asia/Shanghai",
                "SMARTLAB_WEATHER_PROVIDER": "disabled",
            },
            clear=False,
        ):
            config = AgentConfig.from_env()

        self.assertEqual(config.lab_location_name, "测试地点")
        self.assertEqual(config.lab_latitude, 30.1)
        self.assertEqual(config.lab_longitude, 121.2)
        self.assertEqual(config.weather_provider, "disabled")

    def test_open_meteo_client_queries_kunshan_and_summarizes_weather(self):
        captured = {}
        body = {
            "current": {
                "time": "2026-06-04T07:45",
                "temperature_2m": 24.6,
                "apparent_temperature": 25.8,
                "relative_humidity_2m": 82,
                "precipitation": 0.1,
                "weather_code": 61,
                "wind_speed_10m": 9.2,
            },
            "daily": {
                "temperature_2m_max": [28.1],
                "temperature_2m_min": [21.4],
                "precipitation_probability_max": [70],
            },
        }

        def fake_urlopen(request, timeout=0):
            captured["url"] = request.full_url
            captured["timeout"] = timeout
            return FakeResponse(json.dumps(body).encode("utf-8"))

        client = OpenMeteoWeatherClient(AgentConfig(), urlopen=fake_urlopen)

        result = client.get_current_weather()

        self.assertTrue(result["success"])
        parsed = urlparse(captured["url"])
        query = parse_qs(parsed.query)
        self.assertEqual(parsed.netloc, "api.open-meteo.com")
        self.assertEqual(query["latitude"], ["31.37762"])
        self.assertEqual(query["longitude"], ["120.95431"])
        self.assertEqual(query["timezone"], ["Asia/Shanghai"])
        self.assertIn("temperature_2m", query["current"][0])
        self.assertEqual(result["condition"], "小雨")
        self.assertIn("苏州昆山", result["summary"])
        self.assertIn("小雨", result["summary"])
        self.assertEqual(captured["timeout"], 30.0)

    def test_weather_code_descriptions_are_chinese(self):
        self.assertEqual(describe_weather_code(0), "晴")
        self.assertEqual(describe_weather_code(95), "雷雨")
        self.assertEqual(describe_weather_code(999), "未知天气")

    def test_agent_uses_weather_tool_and_publishes_tts(self):
        weather = FakeWeather(
            {
                "success": True,
                "summary": "主人，苏州昆山现在小雨，25度，今天21到28度，建议带伞。",
            }
        )
        tts = FakeTts()
        agent = SmartLabAgent(
            AgentConfig(),
            llm=FakeLlm({"tool": "weather_query", "arguments": {"date": "today"}}),
            ha_client=None,
            tts=tts,
            weather_client=weather,
        )

        result = agent.handle_text("今天天气怎么样", speak=True)

        self.assertTrue(result.success)
        self.assertEqual(result.tool, "weather_query")
        self.assertEqual(weather.calls, 1)
        self.assertEqual(result.spoken_text, "主人，苏州昆山现在小雨，25度，今天21到28度，建议带伞。")
        self.assertEqual(tts.messages[0]["spoken_text"], result.spoken_text)

    def test_weather_failure_returns_clear_spoken_error(self):
        agent = SmartLabAgent(
            AgentConfig(),
            llm=FakeLlm({"tool": "weather_query", "arguments": {}}),
            ha_client=None,
            tts=FakeTts(),
            weather_client=FakeWeather({"success": False, "error": "network down"}),
        )

        result = agent.handle_text("今天外面冷不冷", speak=False)

        self.assertFalse(result.success)
        self.assertEqual(result.tool, "weather_query")
        self.assertIn("天气查询失败", result.spoken_text)

    def test_weather_phrasing_overrides_model_chat_route(self):
        weather = FakeWeather({"success": True, "summary": "主人，苏州昆山今天多云，适合出门。"})
        agent = SmartLabAgent(
            AgentConfig(),
            llm=FakeLlm({"tool": "chat", "arguments": {"response": "我不知道你在哪"}}),
            ha_client=None,
            tts=FakeTts(),
            weather_client=weather,
        )

        result = agent.handle_text("今天会下雨吗", speak=False)

        self.assertTrue(result.success)
        self.assertEqual(result.tool, "weather_query")
        self.assertEqual(result.spoken_text, "主人，苏州昆山今天多云，适合出门。")
        self.assertEqual(agent.llm.prompts, [])

    def test_router_prompt_includes_weather_tool_and_lab_location(self):
        prompt = build_router_prompt("今天天气怎么样", AgentConfig().light_entities, "苏州昆山")

        self.assertIn("weather_query", prompt)
        self.assertIn("苏州昆山", prompt)
        self.assertIn("天气", prompt)


if __name__ == "__main__":
    unittest.main()

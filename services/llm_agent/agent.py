"""Safe first-pass LLM agent for SmartLab."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from .config import AgentConfig
from .ha_client import HomeAssistantClient
from .llm_client import OllamaClient
from .mqtt_tts import MqttTtsPublisher
from .weather import OpenMeteoWeatherClient


BLOCKED_TOOLS = {
    "arm_control",
    "arm_move",
    "open_door",
    "door_control",
    "base_control",
    "navigation",
}

ASSISTANT_NAME = "Friday"
LIGHT_CONFIRM_ATTEMPTS = 6
LIGHT_CONFIRM_DELAY_SECONDS = 0.5


@dataclass
class AgentResult:
    success: bool
    spoken_text: str
    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)
    tool_result: dict[str, Any] | None = None


class SmartLabAgent:
    """Thin, deterministic shell around a local LLM and whitelisted tools."""

    def __init__(
        self,
        config: AgentConfig,
        llm: Any | None = None,
        ha_client: Any | None = None,
        tts: Any | None = None,
        weather_client: Any | None = None,
    ):
        self.config = config
        self.llm = llm or OllamaClient(
            config.ollama_url,
            config.ollama_model,
            timeout_seconds=config.request_timeout_seconds,
        )
        self.ha_client = ha_client or HomeAssistantClient(
            config.ha_url,
            config.ha_token,
            light_webhooks=config.light_webhooks,
            timeout_seconds=config.request_timeout_seconds,
        )
        self.tts = tts or MqttTtsPublisher(
            config.mqtt_host,
            config.mqtt_port,
            config.tts_topic,
            timeout_seconds=config.request_timeout_seconds,
        )
        self.weather_client = weather_client or OpenMeteoWeatherClient(config)

    def handle_text(self, text: str, speak: bool = True) -> AgentResult:
        light_state = _extract_light_control_state(text)
        if light_state:
            intent = {"tool": "light_control", "arguments": {"room": "default", "state": light_state}}
        elif _looks_like_light_state_query(text):
            intent = {"tool": "query_state", "arguments": {"room": "default"}}
        elif _looks_like_weather_query(text):
            intent = {"tool": "weather_query", "arguments": {}}
        else:
            intent = self._classify(text)
        tool = str(intent.get("tool", "chat")).strip()
        arguments = intent.get("arguments") if isinstance(intent.get("arguments"), dict) else {}
        if tool.lower() in {"", "none", "no_tool", "null"}:
            tool = "chat"
        if tool == "query_state" and not _looks_like_light_state_query(text):
            tool = "chat"
            arguments = {}

        if tool in BLOCKED_TOOLS:
            result = AgentResult(
                success=False,
                spoken_text="这个操作需要安全审批，暂时不执行。",
                tool=tool,
                arguments=arguments,
            )
        elif tool == "light_control":
            result = self._handle_light_control(arguments)
        elif tool == "query_state":
            result = self._handle_query_state(arguments)
        elif tool == "weather_query":
            result = self._handle_weather_query(arguments)
        elif tool == "chat":
            result = self._handle_chat(text, arguments)
        else:
            result = AgentResult(
                success=False,
                spoken_text="这个指令我还没有授权工具。",
                tool=tool,
                arguments=arguments,
            )

        if speak and result.spoken_text:
            result.tool_result = result.tool_result or {}
            result.tool_result["tts"] = self.tts.publish(result.spoken_text)
        return result

    def welcome_person(self, name: str, is_known: bool = True, speak: bool = True) -> AgentResult:
        clean_name = str(name or "").strip() or ("guest" if not is_known else "member")
        if is_known:
            prompt = (
                f"You are {ASSISTANT_NAME}, SmartLab's local voice assistant. Write one warm Chinese "
                f"welcome sentence for {clean_name} returning to the lab. "
                "Max 24 Chinese characters. Return only the sentence."
            )
            fallback = f"欢迎回来，{clean_name}"
            kind = "face_known"
        else:
            prompt = (
                f"You are {ASSISTANT_NAME}, SmartLab's local voice assistant. Write one short Chinese "
                "notice that an unknown visitor was detected at the lab door. "
                "Max 24 Chinese characters. Return only the sentence."
            )
            fallback = "检测到访客，请确认身份"
            kind = "face_unknown"

        try:
            spoken_text = self.llm.generate_text(prompt) or fallback
        except Exception:
            spoken_text = fallback
        result = AgentResult(
            success=True,
            spoken_text=_limit(spoken_text, self.config.max_reply_chars),
            tool="face_welcome",
            arguments={"name": clean_name, "is_known": bool(is_known)},
        )
        if speak and result.spoken_text:
            result.tool_result = {"tts": self.tts.publish(result.spoken_text, kind=kind, name=clean_name)}
        return result

    def say_text(self, text: str, speak: bool = True, kind: str = "wake_ack") -> AgentResult:
        spoken_text = _limit(str(text or "").strip(), self.config.max_reply_chars)
        if not spoken_text:
            return AgentResult(
                success=False,
                spoken_text="",
                tool="say",
                arguments={"kind": kind},
                tool_result={"error": "text is required"},
            )
        result = AgentResult(
            success=True,
            spoken_text=spoken_text,
            tool="say",
            arguments={"kind": str(kind or "wake_ack")},
        )
        if speak:
            result.tool_result = {"tts": self.tts.publish(spoken_text, kind=str(kind or "wake_ack"), name="friday")}
        return result

    def _classify(self, text: str) -> dict:
        prompt = build_router_prompt(text, self.config.light_entities, self.config.lab_location_name)
        try:
            return parse_model_json(self.llm.generate_json(prompt))
        except Exception as exc:
            return {
                "tool": "chat",
                "arguments": {"response": f"我没有理解这个指令：{exc}"},
                "confidence": 0.0,
            }

    def _handle_light_control(self, arguments: dict) -> AgentResult:
        room = _normalize_room(arguments.get("room"))
        entity_id = self.config.light_entities.get(room)
        if not entity_id:
            return AgentResult(
                success=False,
                spoken_text=f"没有授权控制{room or '这个房间'}的灯。",
                tool="light_control",
                arguments=arguments,
            )

        state = _normalize_light_state(arguments.get("state"))
        if state not in {"on", "off"}:
            return AgentResult(
                success=False,
                spoken_text="我需要知道是开灯还是关灯。",
                tool="light_control",
                arguments=arguments,
            )

        service = "turn_on" if state == "on" else "turn_off"
        tool_result = self.ha_client.call_service("switch", service, entity_id)
        success = bool(tool_result.get("success"))
        action_text = "打开" if state == "on" else "关闭"
        command_text = "开灯" if state == "on" else "关灯"
        if success and tool_result.get("auth") == "webhook":
            spoken = f"好的，{command_text}命令已发送，状态还未确认。"
        elif success and tool_result.get("status") is not None:
            state_result = _wait_for_light_state(self.ha_client, entity_id, state)
            tool_result["state_check"] = state_result
            actual_state = state_result.get("state")
            if state_result.get("success") and actual_state == state:
                spoken = f"好的，实验室灯已{action_text}"
            elif state_result.get("success") and actual_state == "unavailable":
                success = False
                spoken = f"{command_text}命令已发送，但 HA 显示实验室灯当前离线。"
            elif state_result.get("success"):
                success = False
                spoken = f"{command_text}命令已发送，但 HA 仍显示实验室灯是{_format_light_state(actual_state)}状态。"
            else:
                success = False
                spoken = f"{command_text}命令已发送，但状态确认失败：{state_result.get('error', '未知错误')}"
        elif success:
            spoken = f"好的，实验室灯已{action_text}"
        else:
            spoken = f"灯控失败：{tool_result.get('error', '未知错误')}"
        return AgentResult(
            success=success,
            spoken_text=_limit(spoken, self.config.max_reply_chars),
            tool="light_control",
            arguments={"room": room, "state": state, "entity_id": entity_id},
            tool_result=tool_result,
        )

    def _handle_query_state(self, arguments: dict) -> AgentResult:
        room = _normalize_room(arguments.get("room"))
        entity_id = self.config.light_entities.get(room)
        if not entity_id:
            return AgentResult(
                success=False,
                spoken_text=f"没有授权查询{room or '这个房间'}的状态。",
                tool="query_state",
                arguments=arguments,
            )

        tool_result = self.ha_client.get_state(entity_id)
        success = bool(tool_result.get("success"))
        state = _format_light_state(tool_result.get("state"))
        spoken = f"实验室灯现在是{state}状态。" if success else f"状态查询失败：{tool_result.get('error', '未知错误')}"
        return AgentResult(
            success=success,
            spoken_text=_limit(spoken, self.config.max_reply_chars),
            tool="query_state",
            arguments={"room": room, "entity_id": entity_id},
            tool_result=tool_result,
            )

    def _handle_weather_query(self, arguments: dict) -> AgentResult:
        tool_result = self.weather_client.get_current_weather()
        if not bool(tool_result.get("success")):
            return AgentResult(
                success=False,
                spoken_text=f"天气查询失败：{tool_result.get('error', '未知错误')}",
                tool="weather_query",
                arguments=arguments,
                tool_result=tool_result,
            )
        return AgentResult(
            success=True,
            spoken_text=_limit(str(tool_result.get("summary") or "天气查询成功。"), self.config.max_reply_chars),
            tool="weather_query",
            arguments=arguments,
            tool_result=tool_result,
        )

    def _handle_chat(self, text: str, arguments: dict) -> AgentResult:
        response = str(arguments.get("response") or "").strip()
        if not response or _is_placeholder_chat_response(response):
            response = self.llm.generate_text(
                f"你是 {ASSISTANT_NAME}，SmartLab 实验室的本地智能管家。用中文简短回答，最多 30 个字。\n"
                f"用户：{text}\n助手："
            )
        return AgentResult(
            success=True,
            spoken_text=_limit(response, self.config.max_reply_chars),
            tool="chat",
            arguments=arguments,
        )


def build_router_prompt(text: str, light_entities: dict[str, str], lab_location_name: str = "苏州昆山") -> str:
    rooms = ", ".join(sorted(key for key in light_entities if key != "default"))
    return f"""你是 SmartLab 实验室智能管家 {ASSISTANT_NAME} 的安全指令路由器。只把用户输入转换为 JSON，不要解释。

用户输入：{text}

可用工具：
1. light_control: 控制已授权灯光。arguments={{"room":"lab|实验室","state":"on|off"}}
2. query_state: 查询已授权灯光状态。arguments={{"room":"lab|实验室"}}
3. weather_query: 查询实验室所在地天气。默认地点={lab_location_name}。arguments={{"date":"today"}}
4. chat: 普通对话。arguments={{"response":"简短中文回复"}}

已授权房间：{rooms}

安全规则：
- 机械臂、底盘、门禁、电源总闸都不能执行；如用户要求，返回对应的被禁止工具名。
- 不要返回 Home Assistant entity_id。
- 不要编造未授权房间。
- “介绍实验室”“讲讲实验室”“接收一下实验室”等非灯光状态/控制请求必须返回 chat。
- 只有用户明确提到灯、灯光、开灯、关灯或灯状态时，才能返回 light_control 或 query_state。
- 只有用户询问天气、气温、温度、下雨、带伞、冷不冷、热不热、开窗建议时，返回 weather_query。
- 只返回一个 JSON 对象，格式如下：
{{"tool":"light_control|query_state|weather_query|chat|open_door|arm_control","arguments":{{}},"confidence":0.0}}
"""


def parse_model_json(raw: str | dict) -> dict:
    if isinstance(raw, dict):
        return raw
    text = str(raw).strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text, flags=re.IGNORECASE).strip()
        text = re.sub(r"```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def _normalize_room(value: Any) -> str:
    room = str(value or "default").strip().lower()
    aliases = {
        "实验室": "实验室",
        "lab": "lab",
        "smartlab": "lab",
        "default": "default",
        "这里": "default",
        "灯": "default",
    }
    return aliases.get(room, room)


def _normalize_light_state(value: Any) -> str:
    state = str(value or "").strip().lower()
    if state in {"on", "open", "turn_on", "开", "打开", "开启", "亮"}:
        return "on"
    if state in {"off", "close", "turn_off", "关", "关闭", "关掉", "灭"}:
        return "off"
    return state


def _format_light_state(value: Any) -> str:
    state = str(value or "").strip().lower()
    if state == "on":
        return "开启"
    if state == "off":
        return "关闭"
    if state == "unavailable":
        return "离线"
    if state == "unknown":
        return "未知"
    return str(value or "未知")


def _wait_for_light_state(ha_client: Any, entity_id: str, expected_state: str) -> dict:
    last_result: dict[str, Any] = {}
    for attempt in range(LIGHT_CONFIRM_ATTEMPTS):
        last_result = ha_client.get_state(entity_id)
        actual_state = str(last_result.get("state") or "").strip().lower()
        if not last_result.get("success") or actual_state in {expected_state, "unavailable", "unknown"}:
            return last_result
        if attempt < LIGHT_CONFIRM_ATTEMPTS - 1:
            time.sleep(LIGHT_CONFIRM_DELAY_SECONDS)
    return last_result


def _extract_light_control_state(text: str) -> str:
    raw = str(text or "").strip().lower()
    if not any(term in raw for term in ("灯", "灯光", "light")):
        return ""
    if any(term in raw for term in ("状态", "查询", "查一下", "看一下", "亮着", "开着", "关着", "开了吗", "关了吗")):
        return ""
    if any(term in raw for term in ("开灯", "打开灯", "把灯打开", "打开实验室灯", "开一下灯", "turn on", "light on")):
        return "on"
    if any(term in raw for term in ("关灯", "关闭灯", "把灯关掉", "关掉灯", "关闭实验室灯", "turn off", "light off")):
        return "off"
    return ""


def _looks_like_light_state_query(text: str) -> bool:
    text = str(text or "").strip().lower()
    light_terms = ("灯", "灯光", "light")
    query_terms = ("状态", "查询", "查一下", "看一下", "亮着", "开着", "关着", "开了吗", "关了吗")
    return any(term in text for term in light_terms) and any(term in text for term in query_terms)


def _looks_like_weather_query(text: str) -> bool:
    text = str(text or "").strip().lower()
    weather_terms = (
        "天气",
        "气温",
        "温度",
        "冷不冷",
        "热不热",
        "下雨",
        "有雨",
        "带伞",
        "雨伞",
        "开窗",
        "湿度",
        "风大",
        "weather",
        "rain",
        "temperature",
    )
    return any(term in text for term in weather_terms)


def _is_placeholder_chat_response(text: str) -> bool:
    normalized = str(text or "").strip()
    return normalized in {
        "简短中文回复",
        "这段中文回复",
        "中文回复",
        "简短回复",
    }


def _limit(text: str, max_chars: int) -> str:
    text = str(text).strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "…"

"""Configuration for the SmartLab LLM agent."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_map(name: str, default: dict[str, str]) -> dict[str, str]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return dict(default)

    values = dict(default)
    for item in raw.split(","):
        if not item.strip() or "=" not in item:
            continue
        key, value = item.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    text = raw.strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class AgentConfig:
    """Runtime configuration with safe defaults for the current lab."""

    ollama_url: str = "http://192.168.50.66:11434"
    ollama_model: str = "qwen2.5:14b"
    ha_url: str = "http://192.168.50.55:8123"
    ha_token: str = ""
    mqtt_host: str = "192.168.50.55"
    mqtt_port: int = 1883
    tts_topic: str = "smartlab/alerts/tts"
    http_host: str = "0.0.0.0"
    http_port: int = 8765
    asr_model: str = "base"
    asr_device: str = "cpu"
    asr_compute_type: str = "int8"
    asr_local_files_only: bool = True
    request_timeout_seconds: float = 30.0
    max_reply_chars: int = 60
    lab_location_name: str = "苏州昆山"
    lab_latitude: float = 31.37762
    lab_longitude: float = 120.95431
    lab_timezone: str = "Asia/Shanghai"
    weather_provider: str = "openmeteo"
    light_entities: dict[str, str] = field(
        default_factory=lambda: {
            "lab": "switch.lab_light",
            "实验室": "switch.lab_light",
            "default": "switch.lab_light",
        }
    )
    light_webhooks: dict[str, str] = field(
        default_factory=lambda: {
            "switch.lab_light:on": "smartlab_light_on",
            "switch.lab_light:off": "smartlab_light_off",
        }
    )

    @classmethod
    def from_env(cls) -> "AgentConfig":
        return cls(
            ollama_url=os.environ.get("SMARTLAB_OLLAMA_URL", cls.ollama_url).rstrip("/"),
            ollama_model=os.environ.get("SMARTLAB_OLLAMA_MODEL", cls.ollama_model),
            ha_url=os.environ.get("SMARTLAB_HA_URL", cls.ha_url).rstrip("/"),
            ha_token=os.environ.get("SMARTLAB_HA_TOKEN", ""),
            mqtt_host=os.environ.get("SMARTLAB_MQTT_HOST", cls.mqtt_host),
            mqtt_port=int(os.environ.get("SMARTLAB_MQTT_PORT", str(cls.mqtt_port))),
            tts_topic=os.environ.get("SMARTLAB_TTS_TOPIC", cls.tts_topic),
            http_host=os.environ.get("SMARTLAB_AGENT_HOST", cls.http_host),
            http_port=int(os.environ.get("SMARTLAB_AGENT_PORT", str(cls.http_port))),
            asr_model=os.environ.get("SMARTLAB_ASR_MODEL", cls.asr_model),
            asr_device=os.environ.get("SMARTLAB_ASR_DEVICE", cls.asr_device),
            asr_compute_type=os.environ.get("SMARTLAB_ASR_COMPUTE_TYPE", cls.asr_compute_type),
            asr_local_files_only=_env_bool("SMARTLAB_ASR_LOCAL_FILES_ONLY", cls.asr_local_files_only),
            request_timeout_seconds=float(
                os.environ.get("SMARTLAB_REQUEST_TIMEOUT", str(cls.request_timeout_seconds))
            ),
            lab_location_name=os.environ.get("SMARTLAB_LOCATION_NAME", cls.lab_location_name),
            lab_latitude=_env_float("SMARTLAB_LATITUDE", cls.lab_latitude),
            lab_longitude=_env_float("SMARTLAB_LONGITUDE", cls.lab_longitude),
            lab_timezone=os.environ.get("SMARTLAB_TIMEZONE", cls.lab_timezone),
            weather_provider=os.environ.get("SMARTLAB_WEATHER_PROVIDER", cls.weather_provider),
            light_entities=_env_map(
                "SMARTLAB_LIGHT_ENTITIES",
                {
                    "lab": "switch.lab_light",
                    "实验室": "switch.lab_light",
                    "default": "switch.lab_light",
                },
            ),
            light_webhooks=_env_map(
                "SMARTLAB_LIGHT_WEBHOOKS",
                {
                    "switch.lab_light:on": "smartlab_light_on",
                    "switch.lab_light:off": "smartlab_light_off",
                },
            ),
        )

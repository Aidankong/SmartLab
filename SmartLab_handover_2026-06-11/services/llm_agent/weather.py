"""Read-only weather lookup for Friday."""

from __future__ import annotations

import json
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
import urllib.request


OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


class OpenMeteoWeatherClient:
    """Small Open-Meteo client using the configured SmartLab location."""

    def __init__(self, config, urlopen=urllib.request.urlopen):
        self.config = config
        self.urlopen = urlopen

    def get_current_weather(self) -> dict:
        if str(self.config.weather_provider).lower() not in {"openmeteo", "open-meteo"}:
            return {"success": False, "error": f"weather provider disabled: {self.config.weather_provider}"}

        params = {
            "latitude": f"{self.config.lab_latitude:.5f}",
            "longitude": f"{self.config.lab_longitude:.5f}",
            "timezone": self.config.lab_timezone,
            "forecast_days": "1",
            "current": ",".join(
                [
                    "temperature_2m",
                    "apparent_temperature",
                    "relative_humidity_2m",
                    "precipitation",
                    "weather_code",
                    "wind_speed_10m",
                ]
            ),
            "daily": ",".join(
                [
                    "temperature_2m_max",
                    "temperature_2m_min",
                    "precipitation_probability_max",
                ]
            ),
        }
        url = f"{OPEN_METEO_FORECAST_URL}?{urlencode(params)}"
        request = urllib.request.Request(url, method="GET")
        try:
            with self.urlopen(request, timeout=self.config.request_timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            return {"success": False, "error": f"Open-Meteo HTTP {exc.code}: {exc.reason}"}
        except (URLError, TimeoutError, OSError) as exc:
            return {"success": False, "error": f"Open-Meteo request failed: {exc}"}
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return {"success": False, "error": f"Open-Meteo returned invalid JSON: {exc}"}

        return summarize_weather(payload, self.config.lab_location_name)


def summarize_weather(payload: dict, location_name: str) -> dict:
    current = payload.get("current") if isinstance(payload.get("current"), dict) else {}
    daily = payload.get("daily") if isinstance(payload.get("daily"), dict) else {}
    code = _as_int(current.get("weather_code"))
    condition = describe_weather_code(code)
    temperature = _as_float(current.get("temperature_2m"))
    apparent = _as_float(current.get("apparent_temperature"))
    humidity = _as_int(current.get("relative_humidity_2m"))
    precipitation = _as_float(current.get("precipitation"))
    wind_speed = _as_float(current.get("wind_speed_10m"))
    temp_max = _first_float(daily.get("temperature_2m_max"))
    temp_min = _first_float(daily.get("temperature_2m_min"))
    precipitation_probability = _first_int(daily.get("precipitation_probability_max"))

    parts = [f"主人，{location_name}现在{condition}"]
    if temperature is not None:
        parts.append(f"{_fmt_number(temperature)}度")
    if apparent is not None:
        parts.append(f"体感{_fmt_number(apparent)}度")
    if temp_min is not None and temp_max is not None:
        parts.append(f"今天{_fmt_number(temp_min)}到{_fmt_number(temp_max)}度")
    if precipitation_probability is not None:
        parts.append(f"降水{precipitation_probability}%")
    if wind_speed is not None:
        parts.append(f"风速{_fmt_number(wind_speed)}公里每小时")

    advice = _weather_advice(code, precipitation, precipitation_probability, temperature, humidity)
    summary = "，".join(parts) + f"，{advice}。"
    return {
        "success": True,
        "location": location_name,
        "condition": condition,
        "temperature": temperature,
        "apparent_temperature": apparent,
        "humidity": humidity,
        "precipitation": precipitation,
        "precipitation_probability": precipitation_probability,
        "wind_speed": wind_speed,
        "summary": summary,
        "raw": payload,
    }


def describe_weather_code(code: int | None) -> str:
    if code == 0:
        return "晴"
    if code in {1, 2}:
        return "少云"
    if code == 3:
        return "阴"
    if code in {45, 48}:
        return "雾"
    if code in {51, 53, 55}:
        return "毛毛雨"
    if code in {56, 57, 66, 67}:
        return "冻雨"
    if code == 61:
        return "小雨"
    if code == 63:
        return "中雨"
    if code == 65:
        return "大雨"
    if code == 71:
        return "小雪"
    if code == 73:
        return "中雪"
    if code == 75:
        return "大雪"
    if code == 77:
        return "雪粒"
    if code in {80, 81, 82}:
        return "阵雨"
    if code in {85, 86}:
        return "阵雪"
    if code == 95:
        return "雷雨"
    if code in {96, 99}:
        return "雷雨伴冰雹"
    return "未知天气"


def _weather_advice(
    code: int | None,
    precipitation: float | None,
    precipitation_probability: int | None,
    temperature: float | None,
    humidity: int | None,
) -> str:
    rainy_codes = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
    if code in rainy_codes or (precipitation or 0) > 0 or (precipitation_probability or 0) >= 50:
        return "建议带伞"
    if temperature is not None and temperature >= 32:
        return "注意降温补水"
    if temperature is not None and temperature <= 5:
        return "注意保暖"
    if humidity is not None and humidity >= 85:
        return "空气偏潮"
    return "适合正常出行"


def _first_float(value) -> float | None:
    if isinstance(value, list) and value:
        return _as_float(value[0])
    return _as_float(value)


def _first_int(value) -> int | None:
    if isinstance(value, list) and value:
        return _as_int(value[0])
    return _as_int(value)


def _as_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _fmt_number(value: float) -> str:
    rounded = round(float(value), 1)
    if rounded.is_integer():
        return str(int(rounded))
    return str(rounded)

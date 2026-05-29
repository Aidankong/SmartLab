#!/usr/bin/env python3
"""SmartLab Orange Pi hosted Web console."""

import argparse
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


DEFAULT_STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_ANNOUNCEMENTS_PATH = Path("/etc/smartlab/announcements.json")
SECRET_KEY_PATTERN = r"(?:access[_-]?token|password|passwd|psk|ha[_-]token|token|authorization|secret)"
URL_USERINFO_PATTERN = re.compile(r"(://)([^/?#\s@]+)@")
SECRET_PATTERNS = [
    (
        re.compile(
            rf"((['\"]){SECRET_KEY_PATTERN}\2\s*:\s*(['\"]))(.*?)(\3)",
            re.IGNORECASE,
        ),
        r"\1<redacted>\5",
    ),
    (
        re.compile(
            rf"(--{SECRET_KEY_PATTERN})(\s+|=)([^\s]+)",
            re.IGNORECASE,
        ),
        r"\1\2<redacted>",
    ),
    (
        re.compile(
            rf"((?<![\w-]){SECRET_KEY_PATTERN}(?![\w-])\s*=\s*(['\"]))(.*?)(\2)",
            re.IGNORECASE,
        ),
        r"\1<redacted>\4",
    ),
    (
        re.compile(
            rf"((?<![\w-]){SECRET_KEY_PATTERN}(?![\w-])\s*:\s*(['\"]))(.*?)(\2)",
            re.IGNORECASE,
        ),
        r"\1<redacted>\4",
    ),
    (
        re.compile(
            rf"((?<![\w-]){SECRET_KEY_PATTERN}(?![\w-])\s*=\s*)([^'\"\s][^\s]*)",
            re.IGNORECASE,
        ),
        r"\1<redacted>",
    ),
    (
        re.compile(
            rf"((?<![\w-]){SECRET_KEY_PATTERN}(?![\w-])\s*:\s*)([^'\"\r\n][^\r\n]*)",
            re.IGNORECASE,
        ),
        r"\1<redacted>",
    ),
    (
        re.compile(r"((?<![\w-])token\s+)([^\s]+)", re.IGNORECASE),
        r"\1<redacted>",
    ),
]


@dataclass
class ConsoleConfig:
    host: str = "0.0.0.0"
    port: int = 8080
    face_api_base: str = "http://127.0.0.1:5000"
    ha_base: str = "http://127.0.0.1:8123"
    static_dir: Path = DEFAULT_STATIC_DIR
    announcements_path: Path = DEFAULT_ANNOUNCEMENTS_PATH


def config_from_env(environ=None):
    environ = os.environ if environ is None else environ
    try:
        port = int(environ.get("SMARTLAB_CONSOLE_PORT", "8080"))
    except (TypeError, ValueError):
        port = 8080
    return ConsoleConfig(
        host=environ.get("SMARTLAB_CONSOLE_HOST", "0.0.0.0"),
        port=port,
        face_api_base=environ.get("SMARTLAB_FACE_API", "http://127.0.0.1:5000").rstrip("/"),
        ha_base=environ.get("SMARTLAB_HA_BASE", "http://127.0.0.1:8123").rstrip("/"),
    )


def redact_secrets(value):
    redacted = str(value)
    for pattern, replacement in SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def redact_url(value):
    redacted = URL_USERINFO_PATTERN.sub(r"\1<redacted>@", str(value))
    return redact_secrets(redacted)


def fetch_json(url, method="GET", payload=None, timeout=5, urlopen=urllib.request.urlopen):
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urlopen(request, timeout=timeout) as response:
        body = response.read()
    if not body:
        return {}
    return json.loads(body.decode("utf-8"))


def fetch_bytes(url, timeout=5, urlopen=urllib.request.urlopen):
    request = urllib.request.Request(url)
    with urlopen(request, timeout=timeout) as response:
        return response.read(), dict(response.headers)


def _face_url(config, path, query=None):
    url = f"{config.face_api_base}{path}"
    if query:
        url = f"{url}?{urllib.parse.urlencode(query)}"
    return url


def console_list_face_events(config, status="all", limit=50, fetcher=fetch_json):
    allowed_statuses = {
        "unknown",
        "known",
        "ignored",
        "deleted",
        "all",
        "false_positive",
    }
    if status not in allowed_statuses:
        status = "all"
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 50
    limit = max(1, min(200, limit))
    return fetcher(
        _face_url(config, "/api/faces/events", {"status": status, "limit": limit}),
        timeout=6,
    )


def console_list_people(config, fetcher=fetch_json):
    return fetcher(_face_url(config, "/api/faces/people"), timeout=6)


def _normalize_annotation_items(items):
    if not isinstance(items, (list, tuple)):
        raise ValueError("annotation items must be a list or tuple of mappings")
    normalized = []
    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            raise ValueError(f"annotation item {index} must be a mapping")
        normalized.append(dict(item))
    return normalized


def console_preview_annotations(config, items, fetcher=fetch_json):
    return fetcher(
        _face_url(config, "/api/faces/annotations/preview"),
        method="POST",
        payload={"items": _normalize_annotation_items(items)},
        timeout=10,
    )


def console_apply_annotations(config, items, fetcher=fetch_json):
    return fetcher(
        _face_url(config, "/api/faces/annotations/apply"),
        method="POST",
        payload={"items": _normalize_annotation_items(items)},
        timeout=20,
    )


def _parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return bool(value)


def normalize_console_announcements(config):
    if isinstance(config, Mapping) and isinstance(config.get("config"), Mapping):
        config = config["config"]
    if not isinstance(config, Mapping):
        config = {}
    default_known_text = str(
        config.get("default_known_text") or config.get("known_spoken_text") or ""
    ).strip()
    stranger_enabled = _parse_bool(
        config.get("stranger_enabled", config.get("unknown_spoken_enabled", True))
    )
    stranger_text = str(
        config.get("stranger_text") or config.get("unknown_spoken_text") or ""
    ).strip()
    people = {}
    raw_people = config.get("people", {})
    if isinstance(raw_people, Mapping):
        for name, person in raw_people.items():
            if not isinstance(person, Mapping):
                continue
            clean_name = str(name).strip()
            if not clean_name:
                continue
            people[clean_name] = {
                "enabled": _parse_bool(person.get("enabled", True)),
                "text": str(person.get("text") or "").strip(),
            }
    return {
        "schema_version": 1,
        "default_known_text": default_known_text,
        "stranger_enabled": stranger_enabled,
        "stranger_text": stranger_text,
        "people": people,
    }


def console_get_announcements(config, fetcher=fetch_json):
    result = fetcher(_face_url(config, "/api/faces/announcement-config"), timeout=6)
    return {"ok": True, "config": normalize_console_announcements(result)}


def console_save_announcements(config, payload, fetcher=fetch_json):
    normalized = normalize_console_announcements(payload)
    legacy_payload = {
        "known_spoken_text": normalized["default_known_text"],
        "unknown_spoken_enabled": normalized["stranger_enabled"],
        "unknown_spoken_text": normalized["stranger_text"],
        "people": normalized["people"],
    }
    return fetcher(
        _face_url(config, "/api/faces/announcement-config"),
        method="POST",
        payload=legacy_payload,
        timeout=10,
    )


def run_command(parts, timeout=10, runner=subprocess.run):
    try:
        completed = runner(
            list(parts),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "code": "command_timeout",
            "error": "command timed out",
        }
    except OSError as exc:
        return {
            "ok": False,
            "code": "command_error",
            "error": redact_secrets(exc),
        }
    return {
        "ok": completed.returncode == 0,
        "code": "ok" if completed.returncode == 0 else "command_failed",
        "returncode": completed.returncode,
        "stdout": redact_secrets(completed.stdout),
        "stderr": redact_secrets(completed.stderr),
    }


def _call_fetch_json(fetcher, url, timeout=5):
    try:
        return fetcher(url, timeout=timeout)
    except TypeError:
        return fetcher(url)


def _call_command(command_runner, parts, timeout=None):
    if timeout is None:
        return command_runner(parts)
    try:
        return command_runner(parts, timeout=timeout)
    except TypeError:
        return command_runner(parts)


def _command_stdout(parts, command_runner=run_command):
    result = _call_command(command_runner, parts)
    return str(result.get("stdout", "")).strip()


def _redacted_command_result(result):
    redacted = dict(result)
    for key in ("stdout", "stderr", "error"):
        if key in redacted:
            redacted[key] = redact_secrets(redacted[key])
    return redacted


def build_health(config, fetcher=fetch_json, command_runner=run_command):
    errors = {}
    hostname_result = _redacted_command_result(
        _call_command(command_runner, ["hostname", "-I"])
    )
    uptime_result = _redacted_command_result(_call_command(command_runner, ["uptime", "-p"]))
    ip = str(hostname_result.get("stdout", "")).strip().split()
    uptime = str(uptime_result.get("stdout", "")).strip()
    failed_system_commands = [
        name
        for name, result in (
            ("hostname", hostname_result),
            ("uptime", uptime_result),
        )
        if not result.get("ok")
    ]
    orange_pi_status = (
        "ok"
        if not failed_system_commands
        else "down"
        if len(failed_system_commands) == 2
        else "degraded"
    )

    health = {
        "ok": orange_pi_status == "ok",
        "orange_pi": {
            "status": orange_pi_status,
            "ip": ip[0] if ip else "",
            "uptime": uptime,
            "commands": {
                "hostname": hostname_result,
                "uptime": uptime_result,
            },
        },
        "face": {
            "status": "down",
            "known_people": 0,
            "known_samples": 0,
            "events_total": 0,
            "unknown_events": 0,
            "detector": {},
            "camera_fps": os.environ.get("CAMERA_FPS", "5"),
        },
        "homeassistant": {
            "status": "down",
            "url": redact_url(config.ha_base),
        },
    }

    for command_name in failed_system_commands:
        result = health["orange_pi"]["commands"][command_name]
        errors[f"orange_pi.{command_name}"] = result.get(
            "error", result.get("stderr", result.get("code", "command_failed"))
        )

    try:
        face_health = _call_fetch_json(fetcher, f"{config.face_api_base}/api/health")
        face_status = "ok" if face_health.get("status") == "ok" else "degraded"
        if face_status != "ok":
            health["ok"] = False
        health["face"].update(
            {
                "status": face_status,
                "known_people": face_health.get("known_people", 0),
                "known_samples": face_health.get("known_samples", 0),
                "events_total": face_health.get("events_total", 0),
                "unknown_events": face_health.get("unknown_events", 0),
                "detector": face_health.get("detector", {}),
            }
        )
    except Exception as exc:
        health["ok"] = False
        error = redact_secrets(exc)
        health["face"]["error"] = error
        errors["face"] = error

    try:
        _call_fetch_json(fetcher, f"{config.ha_base}/api/")
        health["homeassistant"]["status"] = "ok"
    except Exception as exc:
        health["ok"] = False
        error = redact_secrets(exc)
        health["homeassistant"]["error"] = error
        errors["homeassistant"] = error

    if errors:
        health["errors"] = errors
    return health


def build_diagnostics(config, fetcher=fetch_json, command_runner=run_command):
    command_specs = {
        "ip_addr": ["ip", "addr"],
        "ip_route": ["ip", "route"],
        "disk": ["df", "-h"],
        "memory": ["free", "-h"],
        "face_service": ["systemctl", "status", "smartlab-face", "--no-pager"],
    }
    health = build_health(config, fetcher=fetcher, command_runner=command_runner)
    commands = {
        name: _call_command(command_runner, parts, timeout=10)
        for name, parts in command_specs.items()
    }
    return {
        "ok": health.get("ok") is True
        and all(result.get("ok") is True for result in commands.values()),
        "health": health,
        "commands": commands,
    }


def json_response(payload, status=200, headers=None):
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    response_headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Content-Length": str(len(body)),
    }
    response_headers.update(headers or {})
    return status, response_headers, body


def error_response(message, code="error", status=400):
    return json_response({"ok": False, "error": str(message), "code": str(code)}, status=status)


def build_parser():
    config = config_from_env()
    parser = argparse.ArgumentParser(description="SmartLab Web console")
    parser.add_argument("--host", default=config.host)
    parser.add_argument("--port", type=int, default=config.port)
    parser.add_argument("--face-api", default=config.face_api_base)
    parser.add_argument("--ha-base", default=config.ha_base)
    parser.add_argument("--static-dir", default=str(DEFAULT_STATIC_DIR))
    parser.add_argument("--announcements", default=str(DEFAULT_ANNOUNCEMENTS_PATH))
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    config = ConsoleConfig(
        host=args.host,
        port=args.port,
        face_api_base=args.face_api.rstrip("/"),
        ha_base=args.ha_base.rstrip("/"),
        static_dir=Path(args.static_dir),
        announcements_path=Path(args.announcements),
    )
    raise SystemExit(f"server scaffold ready: {config.host}:{config.port}")


if __name__ == "__main__":
    main()

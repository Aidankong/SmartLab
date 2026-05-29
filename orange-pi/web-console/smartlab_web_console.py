#!/usr/bin/env python3
"""SmartLab Orange Pi hosted Web console."""

import argparse
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


DEFAULT_STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_ANNOUNCEMENTS_PATH = Path("/etc/smartlab/announcements.json")
SECRET_KEY_PATTERN = r"(?:password|passwd|psk|ha[_-]token|token|authorization|secret)"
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


def build_health(config, fetcher=fetch_json, command_runner=run_command):
    errors = {}
    ip = _command_stdout(["hostname", "-I"], command_runner=command_runner).split()
    uptime = _command_stdout(["uptime", "-p"], command_runner=command_runner)

    health = {
        "ok": True,
        "orange_pi": {
            "status": "ok",
            "ip": ip[0] if ip else "",
            "uptime": uptime,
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
            "url": config.ha_base,
        },
    }

    try:
        face_health = _call_fetch_json(fetcher, f"{config.face_api_base}/api/health")
        face_status = "ok" if face_health.get("status") == "ok" else "degraded"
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
    return {
        "ok": True,
        "health": build_health(
            config, fetcher=fetcher, command_runner=command_runner
        ),
        "commands": {
            name: _call_command(command_runner, parts, timeout=10)
            for name, parts in command_specs.items()
        },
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

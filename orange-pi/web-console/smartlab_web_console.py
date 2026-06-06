#!/usr/bin/env python3
"""SmartLab Orange Pi hosted Web console."""

import argparse
import hmac
import ipaddress
import json
import mimetypes
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


DEFAULT_STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_ANNOUNCEMENTS_PATH = Path("/etc/smartlab/announcements.json")
SERVICE_MAP = {"face": "smartlab-face", "web-console": "smartlab-web-console"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_FACE_UPLOAD_BYTES = MAX_IMAGE_BYTES + 512 * 1024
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
    port: int = 8088
    face_api_base: str = "http://127.0.0.1:5000"
    ha_base: str = "http://127.0.0.1:8123"
    static_dir: Path = DEFAULT_STATIC_DIR
    announcements_path: Path = DEFAULT_ANNOUNCEMENTS_PATH
    admin_token: str = ""
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    mqtt_tts_topic: str = "smartlab/alerts/tts"


def config_from_env(environ=None):
    environ = os.environ if environ is None else environ
    try:
        port = int(environ.get("SMARTLAB_CONSOLE_PORT", "8088"))
    except (TypeError, ValueError):
        port = 8088
    try:
        mqtt_port = int(environ.get("SMARTLAB_MQTT_PORT", "1883"))
    except (TypeError, ValueError):
        mqtt_port = 1883
    return ConsoleConfig(
        host=environ.get("SMARTLAB_CONSOLE_HOST", "0.0.0.0"),
        port=port,
        face_api_base=environ.get("SMARTLAB_FACE_API", "http://127.0.0.1:5000").rstrip("/"),
        ha_base=environ.get("SMARTLAB_HA_BASE", "http://127.0.0.1:8123").rstrip("/"),
        announcements_path=Path(
            environ.get("SMARTLAB_ANNOUNCEMENTS_CONFIG", str(DEFAULT_ANNOUNCEMENTS_PATH))
        ),
        admin_token=environ.get("SMARTLAB_CONSOLE_ADMIN_TOKEN", ""),
        mqtt_host=environ.get("SMARTLAB_MQTT_HOST", "127.0.0.1"),
        mqtt_port=mqtt_port,
        mqtt_tts_topic=environ.get("SMARTLAB_MQTT_TTS_TOPIC", "smartlab/alerts/tts"),
    )


def redact_secrets(value):
    redacted = str(value)
    for pattern, replacement in SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def redact_url(value):
    redacted = URL_USERINFO_PATTERN.sub(r"\1<redacted>@", str(value))
    return redact_secrets(redacted)


def _request_hostname(request_host):
    text = str(request_host or "").strip()
    if not text:
        return ""
    if text.startswith("["):
        end_index = text.find("]")
        if end_index >= 0:
            return text[: end_index + 1]
    return text.split(":", 1)[0]


def _url_netloc(hostname, port=None):
    host = str(hostname or "").strip()
    if not host:
        return ""
    if host.startswith("[") and "]" in host:
        netloc = host
    elif ":" in host:
        netloc = f"[{host}]"
    else:
        netloc = host
    return f"{netloc}:{port}" if port else netloc


def _is_local_url_host(hostname):
    host = str(hostname or "").strip().strip("[]").lower()
    if host in {"localhost", "0.0.0.0"}:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


def browser_safe_ha_url(config, request_host=None):
    raw_url = str(getattr(config, "ha_base", "") or "").rstrip("/")
    parsed = urllib.parse.urlsplit(raw_url)
    if not parsed.scheme or not parsed.hostname:
        return raw_url

    hostname = parsed.hostname
    port = parsed.port
    if _is_local_url_host(hostname):
        browser_host = _request_hostname(request_host)
        if browser_host:
            hostname = browser_host

    netloc = _url_netloc(hostname, port)
    path = parsed.path.rstrip("/")
    return urllib.parse.urlunsplit((parsed.scheme, netloc, path, "", ""))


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


def fetch_bytes(url, timeout=5, urlopen=urllib.request.urlopen, max_bytes=MAX_IMAGE_BYTES):
    request = urllib.request.Request(url)
    with urlopen(request, timeout=timeout) as response:
        body = response.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise ValueError("response too large")
        return body, dict(response.headers)


def post_raw_json(url, content_type, body, timeout=5, urlopen=urllib.request.urlopen):
    headers = {
        "Accept": "application/json",
        "Content-Type": content_type,
        "Content-Length": str(len(body)),
    }
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            response_body = response.read()
    except urllib.error.HTTPError as exc:
        response_body = exc.read()
        if response_body:
            try:
                payload = json.loads(response_body.decode("utf-8"))
                raise ValueError(payload.get("error") or payload.get("message") or payload) from exc
            except (UnicodeDecodeError, json.JSONDecodeError) as parse_exc:
                raise ValueError(exc.reason or exc) from parse_exc
        raise ValueError(exc.reason or exc) from exc
    if not response_body:
        return {}
    return json.loads(response_body.decode("utf-8"))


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


def console_register_face_sample(config, content_type, body, urlopen=urllib.request.urlopen):
    if not str(content_type or "").lower().startswith("multipart/form-data"):
        raise ValueError("face sample upload must use multipart/form-data")
    if not body:
        raise ValueError("face sample upload is empty")
    if len(body) > MAX_FACE_UPLOAD_BYTES:
        raise ValueError("face sample upload is too large")
    return post_raw_json(
        _face_url(config, "/api/register"),
        content_type,
        body,
        timeout=20,
        urlopen=urlopen,
    )


def _parse_camera_rotation(value):
    try:
        degrees = int(str(value).strip() or "0") % 360
    except (TypeError, ValueError) as exc:
        raise ValueError("camera rotation must be one of 0, 90, 180, or 270") from exc
    if degrees not in {0, 90, 180, 270}:
        raise ValueError("camera rotation must be one of 0, 90, 180, or 270")
    return degrees


def console_get_camera_config(config, fetcher=fetch_json):
    return fetcher(_face_url(config, "/api/camera/config"), timeout=6)


def console_set_camera_config(config, payload, fetcher=fetch_json):
    if not isinstance(payload, Mapping):
        raise ValueError("camera config payload must be a mapping")
    return fetcher(
        _face_url(config, "/api/camera/config"),
        method="POST",
        payload={"rotate": _parse_camera_rotation(payload.get("rotate", 0))},
        timeout=10,
    )


WEB_ANNOTATION_ACTIONS = {
    "assign_existing",
    "create_person",
    "reassign",
    "keep_unknown",
    "delete_event",
    "mark_false_positive",
}
WEB_ANNOTATION_PERSON_ACTIONS = {"assign_existing", "create_person", "reassign"}


def _normalize_annotation_items(items):
    if not isinstance(items, (list, tuple)):
        raise ValueError("annotation items must be a list or tuple of mappings")
    normalized = []
    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            raise ValueError(f"annotation item {index} must be a mapping")
        normalized_item = dict(item)
        event_id = normalized_item.get("event_id")
        if event_id is None or not str(event_id).strip():
            raise ValueError(f"annotation item {index} missing event_id")
        action = normalized_item.get("action")
        if action not in WEB_ANNOTATION_ACTIONS:
            raise ValueError(f"annotation item {index} has unsupported action")
        if action in WEB_ANNOTATION_PERSON_ACTIONS:
            person = normalized_item.get("person")
            if person is None or not str(person).strip():
                raise ValueError(f"annotation item {index} missing person")
        normalized.append(normalized_item)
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


def console_preview_announcement(config, payload, command_runner=None):
    if not isinstance(payload, Mapping):
        raise ValueError("preview payload must be a mapping")
    command_runner = run_command if command_runner is None else command_runner
    text = ""
    for key in ("text", "spoken_text", "message", "default_known_text"):
        if payload.get(key) is not None:
            text = str(payload.get(key)).strip()
            if text:
                break
    if not text:
        raise ValueError("missing preview text")
    text = text[:180]
    message = json.dumps(
        {
            "kind": "announcement_preview",
            "spoken_text": text,
            "message": text,
        },
        ensure_ascii=False,
    )
    topic = str(getattr(config, "mqtt_tts_topic", "smartlab/alerts/tts") or "smartlab/alerts/tts")
    result = dict(
        _call_command(
            command_runner,
            [
                "mosquitto_pub",
                "-h",
                str(getattr(config, "mqtt_host", "127.0.0.1") or "127.0.0.1"),
                "-p",
                str(getattr(config, "mqtt_port", 1883) or 1883),
                "-t",
                topic,
                "-m",
                message,
            ],
            timeout=5,
        )
    )
    result.update({"preview": True, "spoken_text": text, "topic": topic})
    return result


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


def _schedule_deferred_restart(callback):
    def run_later():
        time.sleep(0.2)
        callback()

    thread = threading.Thread(target=run_later, daemon=True)
    thread.start()


def restart_console_service(
    name,
    command_runner=run_command,
    defer_self=True,
    scheduler=_schedule_deferred_restart,
):
    service = SERVICE_MAP.get(str(name))
    if not service:
        return {
            "ok": False,
            "code": "invalid_service",
            "error": "invalid service",
        }
    if service == "smartlab-web-console" and defer_self:
        scheduler(lambda: command_runner(["systemctl", "restart", service], timeout=30))
        return {
            "ok": True,
            "code": "scheduled",
            "scheduled": True,
            "service": service,
        }
    return command_runner(["systemctl", "restart", service], timeout=30)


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


def build_health(config, fetcher=fetch_json, command_runner=run_command, request_host=None):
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
            "api_base": redact_url(config.face_api_base),
            "known_people": 0,
            "known_samples": 0,
            "events_total": 0,
            "unknown_events": 0,
            "detector": {},
            "camera_device": "",
            "camera_status": "",
            "camera_fps": os.environ.get("CAMERA_FPS", "5"),
            "camera_rotate": "",
            "quality_gate": {},
            "recognizer_backend": "",
            "recognizer_model": "",
        },
        "homeassistant": {
            "status": "down",
            "url": redact_url(browser_safe_ha_url(config, request_host=request_host)),
            "configured_url": redact_url(config.ha_base),
            "reachable": False,
            "auth_required": False,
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
                "camera_device": face_health.get("camera_device", ""),
                "camera_status": face_health.get("camera_status", face_health.get("status", "")),
                "camera_fps": face_health.get("camera_fps", health["face"]["camera_fps"]),
                "camera_rotate": face_health.get("camera_rotate", ""),
                "quality_gate": face_health.get("quality_gate", {}),
                "roi": face_health.get("roi", {}),
                "recognizer_backend": face_health.get("recognizer_backend", ""),
                "recognizer_model": face_health.get("recognizer_model", ""),
            }
        )
    except Exception as exc:
        health["ok"] = False
        error = redact_secrets(exc)
        health["face"]["error"] = error
        errors["face"] = error

    try:
        _call_fetch_json(fetcher, f"{config.ha_base}/api/")
        health["homeassistant"].update(
            {
                "status": "ok",
                "reachable": True,
                "auth_required": False,
            }
        )
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            health["homeassistant"].update(
                {
                    "status": "auth_required",
                    "reachable": True,
                    "auth_required": True,
                    "http_status": exc.code,
                }
            )
        else:
            health["ok"] = False
            error = redact_secrets(exc)
            health["homeassistant"]["error"] = error
            health["homeassistant"]["http_status"] = exc.code
            errors["homeassistant"] = error
    except Exception as exc:
        health["ok"] = False
        error = redact_secrets(exc)
        health["homeassistant"]["error"] = error
        errors["homeassistant"] = error

    if errors:
        health["errors"] = errors
    return health


def build_diagnostics(config, fetcher=fetch_json, command_runner=run_command, request_host=None):
    command_specs = {
        "ip_addr": ["ip", "addr"],
        "ip_route": ["ip", "route"],
        "disk": ["df", "-h"],
        "memory": ["free", "-h"],
        "face_service": ["systemctl", "status", "smartlab-face", "--no-pager"],
    }
    health = build_health(
        config,
        fetcher=fetcher,
        command_runner=command_runner,
        request_host=request_host,
    )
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


def _json_payload_from_request(handler):
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError as exc:
        raise ValueError("invalid content length") from exc
    if length <= 0:
        return {}
    body = handler.rfile.read(length)
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid JSON body") from exc


def _raw_body_from_request(handler, max_bytes):
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError as exc:
        raise ValueError("invalid content length") from exc
    if length <= 0:
        raise ValueError("empty request body")
    if length > max_bytes:
        raise ValueError("request body too large")
    return handler.rfile.read(length)


def _discard_request_body(handler):
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        return
    if length > 0:
        handler.rfile.read(length)


def _items_from_payload(payload):
    if isinstance(payload, Mapping):
        return payload.get("items", [])
    return payload


def _event_media_url(config, event_id, kind):
    encoded_event_id = urllib.parse.quote(str(event_id), safe="")
    return _face_url(config, f"/api/faces/events/{encoded_event_id}/{kind}")


def _is_loopback_client(client_address):
    host = client_address[0] if isinstance(client_address, tuple) else client_address
    if str(host).lower() == "localhost":
        return True
    try:
        address = ipaddress.ip_address(str(host))
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        return mapped.is_loopback
    return address.is_loopback


def _is_authorized_for_maintenance(config, headers, client_address):
    if _is_loopback_client(client_address):
        return True
    configured_token = str(getattr(config, "admin_token", "") or "")
    if not configured_token:
        return False
    request_token = str(headers.get("X-SmartLab-Admin-Token", "") or "")
    return hmac.compare_digest(configured_token, request_token)


def _is_authorized_for_camera_config(config, headers, client_address):
    if _is_loopback_client(client_address):
        return True
    configured_token = str(getattr(config, "admin_token", "") or "")
    if not configured_token:
        return True
    request_token = str(headers.get("X-SmartLab-Admin-Token", "") or "")
    return hmac.compare_digest(configured_token, request_token)


def _header_value(headers, name):
    wanted = name.lower()
    for key, value in headers.items():
        if str(key).lower() == wanted:
            return value
    return None


def make_handler(config):
    class SmartLabConsoleHandler(BaseHTTPRequestHandler):
        server_version = "SmartLabConsole/1.0"

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)
            try:
                if path in {"/", "/index.html"}:
                    self._send_static("index.html")
                    return
                if path in {"/static/styles.css", "/static/app.js"}:
                    self._send_static(Path(path).name)
                    return
                if path == "/api/console/health":
                    self.send_json_payload(
                        build_health(config, request_host=self.headers.get("Host"))
                    )
                    return
                if path == "/api/console/diagnostics":
                    self.send_json_payload(
                        build_diagnostics(config, request_host=self.headers.get("Host"))
                    )
                    return
                if path == "/api/console/faces/events":
                    self.send_json_payload(
                        console_list_face_events(
                            config,
                            status=query.get("status", ["all"])[0],
                            limit=query.get("limit", [50])[0],
                        )
                    )
                    return
                if path == "/api/console/camera/config":
                    self.send_json_payload(console_get_camera_config(config))
                    return
                if path == "/api/console/camera/snapshot":
                    body, headers = fetch_bytes(
                        _face_url(config, "/api/snapshot"),
                        timeout=10,
                        max_bytes=MAX_IMAGE_BYTES,
                    )
                    content_type = _header_value(headers, "Content-Type") or "image/jpeg"
                    self.send_prepared(
                        (
                            200,
                            {
                                "Content-Type": content_type,
                                "Cache-Control": "no-store",
                            },
                            body,
                        )
                    )
                    return
                event_media = self._parse_event_media_path(path)
                if event_media:
                    event_id, kind = event_media
                    body, headers = fetch_bytes(
                        _event_media_url(config, event_id, kind),
                        timeout=10,
                        max_bytes=MAX_IMAGE_BYTES,
                    )
                    content_type = _header_value(headers, "Content-Type") or mimetypes.guess_type(path)[0]
                    self.send_prepared(
                        (
                            200,
                            {"Content-Type": content_type or "application/octet-stream"},
                            body,
                        )
                    )
                    return
                if path == "/api/console/faces/people":
                    self.send_json_payload(console_list_people(config))
                    return
                if path == "/api/console/announcements":
                    self.send_json_payload(console_get_announcements(config))
                    return
                if path.startswith("/api/"):
                    self.send_api_error("not found", code="not_found", status=404)
                    return
                self.send_api_error("not found", code="not_found", status=404)
            except Exception as exc:
                self.send_api_error(redact_secrets(exc), code="request_failed", status=502)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                if path == "/api/console/camera/config":
                    if not _is_authorized_for_camera_config(config, self.headers, self.client_address):
                        _discard_request_body(self)
                        self.send_api_error("forbidden", code="forbidden", status=403)
                        return
                    payload = _json_payload_from_request(self)
                    self.send_json_payload(console_set_camera_config(config, payload))
                    return
                if path == "/api/console/service/restart":
                    if not _is_authorized_for_maintenance(config, self.headers, self.client_address):
                        _discard_request_body(self)
                        self.send_api_error("forbidden", code="forbidden", status=403)
                        return
                    payload = _json_payload_from_request(self)
                    service_name = str(payload.get("service") or "").strip()
                    if not service_name:
                        raise ValueError("missing service")
                    result = restart_console_service(service_name)
                    status = 200 if result.get("ok") else 400
                    self.send_json_payload(result, status=status)
                    return
                service_name = self._parse_service_restart_path(path)
                if service_name:
                    if not _is_authorized_for_maintenance(config, self.headers, self.client_address):
                        _discard_request_body(self)
                        self.send_api_error("forbidden", code="forbidden", status=403)
                        return
                    result = restart_console_service(service_name)
                    status = 200 if result.get("ok") else 400
                    self.send_json_payload(result, status=status)
                    return
                if path == "/api/console/announcements/preview":
                    if not _is_authorized_for_maintenance(config, self.headers, self.client_address):
                        _discard_request_body(self)
                        self.send_api_error("forbidden", code="forbidden", status=403)
                        return
                    payload = _json_payload_from_request(self)
                    self.send_json_payload(console_preview_announcement(config, payload))
                    return
                if path == "/api/console/announcements":
                    if not _is_authorized_for_maintenance(config, self.headers, self.client_address):
                        _discard_request_body(self)
                        self.send_api_error("forbidden", code="forbidden", status=403)
                        return
                    payload = _json_payload_from_request(self)
                    self.send_json_payload(console_save_announcements(config, payload))
                    return
                if path == "/api/console/faces/annotations/preview":
                    payload = _json_payload_from_request(self)
                    self.send_json_payload(
                        console_preview_annotations(config, _items_from_payload(payload))
                    )
                    return
                if path == "/api/console/faces/annotations/apply":
                    if not _is_authorized_for_maintenance(config, self.headers, self.client_address):
                        _discard_request_body(self)
                        self.send_api_error("forbidden", code="forbidden", status=403)
                        return
                    payload = _json_payload_from_request(self)
                    self.send_json_payload(
                        console_apply_annotations(config, _items_from_payload(payload))
                    )
                    return
                if path == "/api/console/faces/register":
                    if not _is_authorized_for_maintenance(config, self.headers, self.client_address):
                        _discard_request_body(self)
                        self.send_api_error("forbidden", code="forbidden", status=403)
                        return
                    body = _raw_body_from_request(self, MAX_FACE_UPLOAD_BYTES)
                    content_type = _header_value(self.headers, "Content-Type") or ""
                    self.send_json_payload(console_register_face_sample(config, content_type, body))
                    return
                if path.startswith("/api/"):
                    self.send_api_error("not found", code="not_found", status=404)
                    return
                self.send_api_error("not found", code="not_found", status=404)
            except ValueError as exc:
                self.send_api_error(exc, code="invalid_input", status=400)
            except Exception as exc:
                self.send_api_error(redact_secrets(exc), code="request_failed", status=502)

        def send_prepared(self, prepared):
            status, headers, body = prepared
            if isinstance(body, str):
                body = body.encode("utf-8")
            body = body or b""
            headers = dict(headers or {})
            headers.setdefault("Content-Length", str(len(body)))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, str(value))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def send_json_payload(self, payload, status=200):
            self.send_prepared(json_response(payload, status=status))

        def send_api_error(self, message, code="request_failed", status=500):
            self.send_prepared(error_response(message, code=code, status=status))

        def log_message(self, format, *args):
            return

        def _send_static(self, relative_path):
            path = config.static_dir / relative_path
            if not path.is_file():
                self.send_api_error("not found", code="not_found", status=404)
                return
            content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            self.send_prepared(
                (
                    200,
                    {"Content-Type": content_type, "Content-Length": str(path.stat().st_size)},
                    path.read_bytes(),
                )
            )

        def _parse_event_media_path(self, path):
            prefix = "/api/console/faces/events/"
            if not path.startswith(prefix):
                return None
            tail = path[len(prefix) :]
            for suffix in ("/thumb", "/image"):
                if tail.endswith(suffix):
                    raw_event_id = tail[: -len(suffix)]
                    if raw_event_id:
                        return urllib.parse.unquote(raw_event_id), suffix.lstrip("/")
            return None

        def _parse_service_restart_path(self, path):
            prefix = "/api/console/services/"
            suffix = "/restart"
            if not path.startswith(prefix) or not path.endswith(suffix):
                return None
            raw_name = path[len(prefix) : -len(suffix)]
            if not raw_name:
                return None
            return urllib.parse.unquote(raw_name)

    return SmartLabConsoleHandler


def run_server(config):
    server = ThreadingHTTPServer((config.host, config.port), make_handler(config))
    host = config.host if config.host not in {"", "0.0.0.0"} else "127.0.0.1"
    print(f"SmartLab Web console listening on http://{host}:{server.server_port}")
    server.serve_forever()


def build_parser():
    config = config_from_env()
    parser = argparse.ArgumentParser(description="SmartLab Web console")
    parser.add_argument("--host", default=config.host)
    parser.add_argument("--port", type=int, default=config.port)
    parser.add_argument("--face-api", default=config.face_api_base)
    parser.add_argument("--ha-base", default=config.ha_base)
    parser.add_argument("--static-dir", default=str(DEFAULT_STATIC_DIR))
    parser.add_argument("--announcements", default=str(config.announcements_path))
    parser.add_argument("--admin-token", default=config.admin_token)
    parser.add_argument("--mqtt-host", default=config.mqtt_host)
    parser.add_argument("--mqtt-port", type=int, default=config.mqtt_port)
    parser.add_argument("--mqtt-tts-topic", default=config.mqtt_tts_topic)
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
        admin_token=args.admin_token,
        mqtt_host=args.mqtt_host,
        mqtt_port=args.mqtt_port,
        mqtt_tts_topic=args.mqtt_tts_topic,
    )
    run_server(config)


if __name__ == "__main__":
    main()

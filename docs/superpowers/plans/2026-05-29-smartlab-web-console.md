# SmartLab Web Console Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an Orange Pi hosted SmartLab Web console for daily health checks, face review, announcement text management, device maintenance, and diagnostics while keeping serial tools as rescue-only fallback.

**Architecture:** Add a lightweight Python standard-library Web service under `orange-pi/web-console` that serves static HTML/CSS/JS and exposes `/api/console/*` endpoints. The console aggregates local Orange Pi facts, proxies existing face API calls through loopback, and owns Web-specific health, diagnostics, service restart, and announcement settings behavior. Existing face recognition code remains the source for event storage, recognition, people samples, and annotation application.

**Tech Stack:** Python standard library (`http.server`, `urllib`, `json`, `subprocess`, `unittest`), static HTML/CSS/JavaScript, existing SmartLab face API, systemd on Orange Pi, PowerShell shortcut helper on Windows.

---

## Scope Check

This plan implements the first Web console release described in `docs/superpowers/specs/2026-05-29-smartlab-web-console-design.md`. It is one coherent subsystem because each page depends on the same hosted console service and shared browser shell. Model training, WAN access, full firmware management, Electron, and a full Home Assistant admin UI stay outside this plan.

## File Structure

- Create `orange-pi/web-console/smartlab_web_console.py`
  - Web server entry point.
  - Static file serving.
  - `/api/console/*` routing.
  - Health and diagnostics aggregation.
  - Face API proxy.
  - Announcement config compatibility layer.
  - Service restart wrapper with allow-listed service names.
- Create `orange-pi/web-console/static/index.html`
  - Single-page shell with Overview, Faces, Announcements, Device, and Diagnostics sections.
- Create `orange-pi/web-console/static/styles.css`
  - Quiet operational visual system with stable table rows, badges, buttons, responsive layout, and non-overlapping text.
- Create `orange-pi/web-console/static/app.js`
  - Browser state, API helpers, rendering, queue management, forms, and error states.
- Create `orange-pi/web-console/smartlab-web-console.service`
  - systemd unit for Orange Pi.
- Create `orange-pi/web-console/tests/test_smartlab_web_console.py`
  - Backend unit tests loaded with `importlib.util` because `orange-pi` contains a hyphen.
- Create `tools/create_smartlab_web_shortcut.ps1`
  - Windows helper that creates or updates a desktop shortcut opening the Web console URL.
- Modify `rk1126b/face-recognition/smartlab_face_node.py`
  - Make `FaceAnnouncementConfig` compatible with `/etc/smartlab/announcements.json` while preserving old API keys for existing tools.
  - Keep per-person greeting compatibility with the current known face metadata.
- Modify `rk1126b/face-recognition/tests/test_smartlab_face_node.py`
  - Add coverage for new announcement config normalization and legacy compatibility.
- Modify `docs/hardware/orange-pi-face-hub.md`
  - Document Web console deployment, service management, URL, and shortcut helper.
- Modify `.gitignore`
  - Ignore local Web console diagnostics and browser caches if new paths are introduced.

---

### Task 1: Backend Scaffold And Response Helpers

**Files:**
- Create: `orange-pi/web-console/smartlab_web_console.py`
- Create: `orange-pi/web-console/tests/test_smartlab_web_console.py`

- [ ] **Step 1: Write failing tests for response helpers and route matching**

Create `orange-pi/web-console/tests/test_smartlab_web_console.py` with this initial content:

```python
import importlib.util
import json
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "smartlab_web_console.py"


def load_module():
    spec = importlib.util.spec_from_file_location("smartlab_web_console", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SmartLabWebConsoleScaffoldTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_json_response_bytes_are_utf8_single_object(self):
        status, headers, body = self.mod.json_response({"ok": True, "message": "欢迎回来"})
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload, {"ok": True, "message": "欢迎回来"})

    def test_error_response_shape_has_ok_false_and_code(self):
        status, headers, body = self.mod.error_response("face api unavailable", code="face_unavailable", status=503)
        self.assertEqual(status, 503)
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(
            json.loads(body.decode("utf-8")),
            {"ok": False, "error": "face api unavailable", "code": "face_unavailable"},
        )

    def test_console_config_defaults_to_orange_pi_ports(self):
        config = self.mod.ConsoleConfig()
        self.assertEqual(config.host, "0.0.0.0")
        self.assertEqual(config.port, 8080)
        self.assertEqual(config.face_api_base, "http://127.0.0.1:5000")
        self.assertEqual(config.ha_base, "http://127.0.0.1:8123")
```

- [ ] **Step 2: Run the scaffold tests and verify they fail**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
```

Expected: `FAILED` with an import or missing attribute error for `smartlab_web_console.py`.

- [ ] **Step 3: Add the minimal backend scaffold**

Create `orange-pi/web-console/smartlab_web_console.py` with:

```python
#!/usr/bin/env python3
"""SmartLab Orange Pi hosted Web console."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_ANNOUNCEMENTS_PATH = Path("/etc/smartlab/announcements.json")


@dataclass
class ConsoleConfig:
    host: str = os.environ.get("SMARTLAB_CONSOLE_HOST", "0.0.0.0")
    port: int = int(os.environ.get("SMARTLAB_CONSOLE_PORT", "8080"))
    face_api_base: str = os.environ.get("SMARTLAB_FACE_API", "http://127.0.0.1:5000").rstrip("/")
    ha_base: str = os.environ.get("SMARTLAB_HA_BASE", "http://127.0.0.1:8123").rstrip("/")
    static_dir: Path = DEFAULT_STATIC_DIR
    announcements_path: Path = DEFAULT_ANNOUNCEMENTS_PATH


def json_response(payload, status=200, headers=None):
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    response_headers = {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(body))}
    response_headers.update(headers or {})
    return status, response_headers, body


def error_response(message, code="error", status=400):
    return json_response({"ok": False, "error": str(message), "code": str(code)}, status=status)


def build_parser():
    parser = argparse.ArgumentParser(description="SmartLab Web console")
    parser.add_argument("--host", default=ConsoleConfig.host)
    parser.add_argument("--port", type=int, default=ConsoleConfig.port)
    parser.add_argument("--face-api", default=ConsoleConfig.face_api_base)
    parser.add_argument("--ha-base", default=ConsoleConfig.ha_base)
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
```

- [ ] **Step 4: Run scaffold tests and compile check**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
python -m py_compile orange-pi\web-console\smartlab_web_console.py
```

Expected: both commands pass.

- [ ] **Step 5: Commit scaffold**

```powershell
git add orange-pi\web-console\smartlab_web_console.py orange-pi\web-console\tests\test_smartlab_web_console.py
git commit -m "Add SmartLab web console scaffold"
```

---

### Task 2: HTTP Client, Command Runner, And Redaction Primitives

**Files:**
- Modify: `orange-pi/web-console/smartlab_web_console.py`
- Modify: `orange-pi/web-console/tests/test_smartlab_web_console.py`

- [ ] **Step 1: Add failing primitive tests**

Append these tests to `SmartLabWebConsoleScaffoldTests`:

```python
    def test_redact_secrets_masks_password_token_and_authorization(self):
        text = "wifi password=11223344 token abc Authorization: Bearer secret"
        redacted = self.mod.redact_secrets(text)
        self.assertNotIn("11223344", redacted)
        self.assertNotIn("Bearer secret", redacted)
        self.assertIn("password=<redacted>", redacted)
        self.assertIn("Authorization: <redacted>", redacted)

    def test_fetch_json_returns_payload_and_status(self):
        calls = []

        class FakeResponse:
            headers = {"Content-Type": "application/json"}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"status":"ok"}'

        def fake_urlopen(request, timeout):
            calls.append((request.full_url, timeout))
            return FakeResponse()

        payload = self.mod.fetch_json("http://face/api/health", urlopen=fake_urlopen, timeout=3)
        self.assertEqual(payload, {"status": "ok"})
        self.assertEqual(calls, [("http://face/api/health", 3)])

    def test_run_command_timeout_is_reported_as_single_object(self):
        def fake_run(*_args, **_kwargs):
            raise self.mod.subprocess.TimeoutExpired(["systemctl"], 5)

        result = self.mod.run_command(["systemctl", "status", "smartlab-face"], runner=fake_run, timeout=5)
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "command_timeout")
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
```

Expected: `FAILED` for missing `redact_secrets`, `fetch_json`, and `run_command`.

- [ ] **Step 3: Implement primitives**

Add imports:

```python
import re
import subprocess
import urllib.error
import urllib.request
```

Add these functions below `error_response`:

```python
SECRET_PATTERNS = [
    (re.compile(r"(password\s*=\s*)([^\s]+)", re.IGNORECASE), r"\1<redacted>"),
    (re.compile(r"(token\s+)([^\s]+)", re.IGNORECASE), r"\1<redacted>"),
    (re.compile(r"(Authorization:\s*)([^\r\n]+)", re.IGNORECASE), r"\1<redacted>"),
]


def redact_secrets(value):
    text = str(value)
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def fetch_json(url, method="GET", payload=None, timeout=5, urlopen=urllib.request.urlopen):
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urlopen(request, timeout=timeout) as response:
        body = response.read()
    return json.loads(body.decode("utf-8") or "{}")


def fetch_bytes(url, timeout=5, urlopen=urllib.request.urlopen):
    with urlopen(url, timeout=timeout) as response:
        return response.read(), dict(getattr(response, "headers", {}) or {})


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
        return {
            "ok": completed.returncode == 0,
            "code": "ok" if completed.returncode == 0 else "command_failed",
            "returncode": completed.returncode,
            "stdout": redact_secrets(completed.stdout),
            "stderr": redact_secrets(completed.stderr),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "code": "command_timeout", "error": "command timed out"}
    except OSError as exc:
        return {"ok": False, "code": "command_error", "error": redact_secrets(exc)}
```

- [ ] **Step 4: Run primitive tests**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
python -m py_compile orange-pi\web-console\smartlab_web_console.py
```

Expected: both pass.

- [ ] **Step 5: Commit primitives**

```powershell
git add orange-pi\web-console\smartlab_web_console.py orange-pi\web-console\tests\test_smartlab_web_console.py
git commit -m "Add web console backend primitives"
```

---

### Task 3: Health And Diagnostics Aggregation

**Files:**
- Modify: `orange-pi/web-console/smartlab_web_console.py`
- Modify: `orange-pi/web-console/tests/test_smartlab_web_console.py`

- [ ] **Step 1: Add failing health tests**

Append:

```python
    def test_build_health_combines_face_ha_and_system_state(self):
        config = self.mod.ConsoleConfig()

        def fake_fetch(url, **_kwargs):
            if url.endswith(":5000/api/health"):
                return {
                    "status": "ok",
                    "known_people": 1,
                    "known_samples": 3,
                    "events_total": 7,
                    "unknown_events": 2,
                    "detector": {"backend": "opencv_cascade", "available": True},
                }
            if url.endswith(":8123/api/"):
                return {"message": "API running."}
            raise AssertionError(url)

        def fake_command(parts, **_kwargs):
            command = " ".join(parts)
            if command.startswith("hostname -I"):
                return {"ok": True, "stdout": "192.168.10.55\n", "stderr": ""}
            if command.startswith("uptime -p"):
                return {"ok": True, "stdout": "up 2 hours\n", "stderr": ""}
            return {"ok": True, "stdout": "", "stderr": ""}

        health = self.mod.build_health(config, fetcher=fake_fetch, command_runner=fake_command)
        self.assertTrue(health["ok"])
        self.assertEqual(health["orange_pi"]["ip"], "192.168.10.55")
        self.assertEqual(health["face"]["known_people"], 1)
        self.assertEqual(health["homeassistant"]["status"], "ok")

    def test_build_health_degrades_when_face_api_is_down(self):
        config = self.mod.ConsoleConfig()

        def fake_fetch(url, **_kwargs):
            if url.endswith(":5000/api/health"):
                raise RuntimeError("connection refused")
            return {"message": "API running."}

        health = self.mod.build_health(config, fetcher=fake_fetch, command_runner=lambda *_a, **_k: {"ok": False, "stdout": "", "stderr": ""})
        self.assertFalse(health["ok"])
        self.assertEqual(health["face"]["status"], "down")
        self.assertEqual(health["face"]["error"], "connection refused")
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
```

Expected: `FAILED` for missing `build_health`.

- [ ] **Step 3: Implement health helpers**

Add:

```python
def _command_stdout(parts, command_runner=run_command):
    result = command_runner(parts)
    return str(result.get("stdout", "") if isinstance(result, dict) else "").strip()


def build_health(config, fetcher=fetch_json, command_runner=run_command):
    health = {
        "ok": True,
        "orange_pi": {
            "status": "ok",
            "ip": _command_stdout(["hostname", "-I"], command_runner).split()[0:1],
            "uptime": _command_stdout(["uptime", "-p"], command_runner),
        },
        "face": {"status": "unknown"},
        "homeassistant": {"status": "unknown"},
    }
    if isinstance(health["orange_pi"]["ip"], list):
        health["orange_pi"]["ip"] = health["orange_pi"]["ip"][0] if health["orange_pi"]["ip"] else ""

    try:
        face = fetcher(f"{config.face_api_base}/api/health", timeout=4)
        health["face"] = {
            "status": "ok" if face.get("status") == "ok" else "degraded",
            "known_people": int(face.get("known_people", 0) or 0),
            "known_samples": int(face.get("known_samples", 0) or 0),
            "events_total": int(face.get("events_total", 0) or 0),
            "unknown_events": int(face.get("unknown_events", 0) or 0),
            "detector": face.get("detector", {}),
            "camera_fps": os.environ.get("CAMERA_FPS", "5"),
        }
    except Exception as exc:
        health["ok"] = False
        health["face"] = {"status": "down", "error": redact_secrets(exc)}

    try:
        fetcher(f"{config.ha_base}/api/", timeout=4)
        health["homeassistant"] = {"status": "ok", "url": config.ha_base}
    except Exception as exc:
        health["ok"] = False
        health["homeassistant"] = {"status": "down", "url": config.ha_base, "error": redact_secrets(exc)}

    return health


def build_diagnostics(config, fetcher=fetch_json, command_runner=run_command):
    commands = {
        "ip_addr": ["ip", "addr"],
        "ip_route": ["ip", "route"],
        "disk": ["df", "-h"],
        "memory": ["free", "-h"],
        "face_service": ["systemctl", "status", "smartlab-face", "--no-pager"],
    }
    results = {name: command_runner(parts, timeout=10) for name, parts in commands.items()}
    return {"ok": True, "health": build_health(config, fetcher=fetcher, command_runner=command_runner), "commands": results}
```

- [ ] **Step 4: Run health tests**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
python -m py_compile orange-pi\web-console\smartlab_web_console.py
```

Expected: pass.

- [ ] **Step 5: Commit health aggregation**

```powershell
git add orange-pi\web-console\smartlab_web_console.py orange-pi\web-console\tests\test_smartlab_web_console.py
git commit -m "Add SmartLab web console health aggregation"
```

---

### Task 4: Face API Proxy And Annotation Queue Backend

**Files:**
- Modify: `orange-pi/web-console/smartlab_web_console.py`
- Modify: `orange-pi/web-console/tests/test_smartlab_web_console.py`

- [ ] **Step 1: Add failing face proxy tests**

Append:

```python
    def test_face_proxy_builds_expected_event_url(self):
        urls = []
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")

        def fake_fetch(url, **_kwargs):
            urls.append(url)
            return {"ok": True, "events": [{"event_id": "evt1"}]}

        result = self.mod.console_list_face_events(config, status="unknown", limit=20, fetcher=fake_fetch)
        self.assertEqual(result["events"][0]["event_id"], "evt1")
        self.assertEqual(urls, ["http://face.local:5000/api/faces/events?status=unknown&limit=20"])

    def test_face_proxy_apply_annotations_returns_partial_failure_payload(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")
        payloads = []

        def fake_fetch(url, method="GET", payload=None, **_kwargs):
            payloads.append((url, method, payload))
            return {
                "ok": False,
                "results": [
                    {"event_id": "evt1", "status": "applied"},
                    {"event_id": "evt2", "status": "failed", "error": "event not found"},
                ],
            }

        result = self.mod.console_apply_annotations(config, [{"event_id": "evt1", "action": "keep_unknown"}], fetcher=fake_fetch)
        self.assertFalse(result["ok"])
        self.assertEqual(payloads[0][0], "http://face.local:5000/api/faces/annotations/apply")
        self.assertEqual(payloads[0][1], "POST")
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
```

Expected: missing `console_list_face_events` and `console_apply_annotations`.

- [ ] **Step 3: Implement face proxy functions**

Add imports:

```python
import urllib.parse
```

Add:

```python
def _face_url(config, path, query=None):
    url = f"{config.face_api_base}{path}"
    if query:
        url = f"{url}?{urllib.parse.urlencode(query)}"
    return url


def console_list_face_events(config, status="all", limit=50, fetcher=fetch_json):
    status = status if status in {"unknown", "known", "ignored", "deleted", "all", "false_positive"} else "all"
    limit = max(1, min(int(limit or 50), 200))
    return fetcher(_face_url(config, "/api/faces/events", {"status": status, "limit": limit}), timeout=6)


def console_list_people(config, fetcher=fetch_json):
    return fetcher(_face_url(config, "/api/faces/people"), timeout=6)


def console_preview_annotations(config, items, fetcher=fetch_json):
    return fetcher(_face_url(config, "/api/faces/annotations/preview"), method="POST", payload={"items": list(items)}, timeout=10)


def console_apply_annotations(config, items, fetcher=fetch_json):
    return fetcher(_face_url(config, "/api/faces/annotations/apply"), method="POST", payload={"items": list(items)}, timeout=20)
```

- [ ] **Step 4: Run face proxy tests**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
python -m py_compile orange-pi\web-console\smartlab_web_console.py
```

Expected: pass.

- [ ] **Step 5: Commit face proxy backend**

```powershell
git add orange-pi\web-console\smartlab_web_console.py orange-pi\web-console\tests\test_smartlab_web_console.py
git commit -m "Add web console face API proxy helpers"
```

---

### Task 5: Announcement Config Compatibility

**Files:**
- Modify: `rk1126b/face-recognition/smartlab_face_node.py`
- Modify: `rk1126b/face-recognition/tests/test_smartlab_face_node.py`
- Modify: `orange-pi/web-console/smartlab_web_console.py`
- Modify: `orange-pi/web-console/tests/test_smartlab_web_console.py`

- [ ] **Step 1: Add failing face-node announcement tests**

In `rk1126b/face-recognition/tests/test_smartlab_face_node.py`, add tests near the existing announcement or face store tests:

```python
    def test_announcement_config_prefers_etc_schema_and_keeps_legacy_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            etc_path = Path(tmp) / "announcements.json"
            etc_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "default_known_text": "欢迎回来",
                        "stranger_enabled": False,
                        "stranger_text": "检测到陌生人",
                        "people": {"Aidan": {"enabled": True, "text": "欢迎回来，Aidan"}},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            config = self.mod.FaceAnnouncementConfig(data_dir, config_path=etc_path).load()
            self.assertEqual(config["known_spoken_text"], "欢迎回来")
            self.assertFalse(config["unknown_spoken_enabled"])
            self.assertEqual(config["people"]["Aidan"]["text"], "欢迎回来，Aidan")

    def test_add_announcement_fields_uses_person_override_before_default(self):
        match = {"is_known": True, "name": "Aidan", "greeting": ""}
        config = {
            "known_spoken_text": "欢迎回来",
            "unknown_spoken_enabled": False,
            "unknown_spoken_text": "检测到陌生人",
            "people": {"Aidan": {"enabled": True, "text": "欢迎回来，Aidan"}},
        }
        result = self.mod.add_announcement_fields(match, config)
        self.assertEqual(result["spoken_text"], "欢迎回来，Aidan")
```

- [ ] **Step 2: Run face-node tests and verify they fail**

Run:

```powershell
python -m unittest discover -s rk1126b\face-recognition\tests -p "test_*.py"
```

Expected: `FAILED` because `FaceAnnouncementConfig` lacks `config_path` support and person override support.

- [ ] **Step 3: Update `FaceAnnouncementConfig`**

In `rk1126b/face-recognition/smartlab_face_node.py`, replace the current `DEFAULT_ANNOUNCEMENT_CONFIG` and `FaceAnnouncementConfig` block with behavior equivalent to:

```python
DEFAULT_ANNOUNCEMENT_CONFIG = {
    "schema_version": 1,
    "known_spoken_text": "欢迎回来",
    "unknown_spoken_enabled": True,
    "unknown_spoken_text": "注意，检测到陌生人进入实验室",
    "people": {},
}


def announcement_config_path():
    return Path(os.environ.get("SMARTLAB_ANNOUNCEMENTS_CONFIG", "/etc/smartlab/announcements.json"))


class FaceAnnouncementConfig:
    def __init__(self, data_dir, config_path=None):
        self.path = Path(config_path) if config_path else announcement_config_path()
        self.legacy_path = Path(data_dir) / "announcement_config.json"

    def load(self):
        config = dict(DEFAULT_ANNOUNCEMENT_CONFIG)
        source = self.path if self.path.exists() else self.legacy_path
        if source.exists():
            try:
                loaded = json.loads(source.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    config.update(loaded)
            except (OSError, json.JSONDecodeError):
                LOG.warning("Could not read announcement config: %s", source)
        return self.normalize(config)

    def normalize(self, config):
        merged = dict(DEFAULT_ANNOUNCEMENT_CONFIG)
        merged.update(config or {})
        known_text = merged.get("known_spoken_text", merged.get("default_known_text"))
        unknown_enabled = merged.get("unknown_spoken_enabled", merged.get("stranger_enabled", True))
        unknown_text = merged.get("unknown_spoken_text", merged.get("stranger_text"))
        people = {}
        for name, info in (merged.get("people") or {}).items():
            if isinstance(info, dict):
                people[str(name)] = {"enabled": parse_bool(info.get("enabled", True)), "text": str(info.get("text", "")).strip()}
        return {
            "schema_version": 1,
            "known_spoken_text": str(known_text or DEFAULT_ANNOUNCEMENT_CONFIG["known_spoken_text"]).strip(),
            "unknown_spoken_enabled": parse_bool(unknown_enabled),
            "unknown_spoken_text": str(unknown_text or DEFAULT_ANNOUNCEMENT_CONFIG["unknown_spoken_text"]).strip(),
            "default_known_text": str(known_text or DEFAULT_ANNOUNCEMENT_CONFIG["known_spoken_text"]).strip(),
            "stranger_enabled": parse_bool(unknown_enabled),
            "stranger_text": str(unknown_text or DEFAULT_ANNOUNCEMENT_CONFIG["unknown_spoken_text"]).strip(),
            "people": people,
        }

    def save(self, updates):
        config = self.load()
        config.update(updates or {})
        config = self.normalize(config)
        payload = {
            "schema_version": 1,
            "default_known_text": config["known_spoken_text"],
            "stranger_enabled": config["unknown_spoken_enabled"],
            "stranger_text": config["unknown_spoken_text"],
            "people": config.get("people", {}),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return config
```

Update `add_announcement_fields` so it checks person override first:

```python
def _person_announcement(match, config):
    name = str(match.get("name", "")).strip()
    info = (config.get("people") or {}).get(name) if name else None
    if isinstance(info, dict) and parse_bool(info.get("enabled", True)):
        text = str(info.get("text", "")).strip()
        if text:
            return text
    return ""
```

Then in the known-person branch:

```python
spoken_text = (
    _person_announcement(match, config)
    or str(match.get("greeting") or config.get("known_spoken_text") or DEFAULT_ANNOUNCEMENT_CONFIG["known_spoken_text"]).strip()
)
```

- [ ] **Step 4: Add Web console announcement tests**

Append to `test_smartlab_web_console.py`:

```python
    def test_console_announcement_payload_maps_to_face_api_legacy_shape(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")
        calls = []

        def fake_fetch(url, method="GET", payload=None, **_kwargs):
            calls.append((url, method, payload))
            return {"ok": True, "config": payload or {}}

        result = self.mod.console_save_announcements(
            config,
            {"default_known_text": "欢迎回来", "stranger_enabled": False, "stranger_text": "检测到陌生人"},
            fetcher=fake_fetch,
        )
        self.assertTrue(result["ok"])
        self.assertEqual(calls[0][0], "http://face.local:5000/api/faces/announcement-config")
        self.assertEqual(calls[0][2]["known_spoken_text"], "欢迎回来")
        self.assertFalse(calls[0][2]["unknown_spoken_enabled"])
```

- [ ] **Step 5: Implement Web console announcement helpers**

Add:

```python
def normalize_console_announcements(config):
    source = config.get("config", config) if isinstance(config, dict) else {}
    return {
        "schema_version": 1,
        "default_known_text": str(source.get("default_known_text") or source.get("known_spoken_text") or "欢迎回来"),
        "stranger_enabled": bool(source.get("stranger_enabled", source.get("unknown_spoken_enabled", True))),
        "stranger_text": str(source.get("stranger_text") or source.get("unknown_spoken_text") or "检测到陌生人"),
        "people": source.get("people", {}) if isinstance(source.get("people", {}), dict) else {},
    }


def console_get_announcements(config, fetcher=fetch_json):
    payload = fetcher(_face_url(config, "/api/faces/announcement-config"), timeout=6)
    return {"ok": True, "config": normalize_console_announcements(payload)}


def console_save_announcements(config, payload, fetcher=fetch_json):
    normalized = normalize_console_announcements(payload)
    face_payload = {
        "known_spoken_text": normalized["default_known_text"],
        "unknown_spoken_enabled": normalized["stranger_enabled"],
        "unknown_spoken_text": normalized["stranger_text"],
        "people": normalized["people"],
    }
    return fetcher(_face_url(config, "/api/faces/announcement-config"), method="POST", payload=face_payload, timeout=10)
```

- [ ] **Step 6: Run announcement tests**

Run:

```powershell
python -m unittest discover -s rk1126b\face-recognition\tests -p "test_*.py"
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
python -m py_compile rk1126b\face-recognition\smartlab_face_node.py orange-pi\web-console\smartlab_web_console.py
```

Expected: all pass.

- [ ] **Step 7: Commit announcement compatibility**

```powershell
git add rk1126b\face-recognition\smartlab_face_node.py rk1126b\face-recognition\tests\test_smartlab_face_node.py orange-pi\web-console\smartlab_web_console.py orange-pi\web-console\tests\test_smartlab_web_console.py
git commit -m "Add shared announcement config compatibility"
```

---

### Task 6: HTTP Router, Static Serving, And Service Controls

**Files:**
- Modify: `orange-pi/web-console/smartlab_web_console.py`
- Modify: `orange-pi/web-console/tests/test_smartlab_web_console.py`

- [ ] **Step 1: Add failing route tests**

Append:

```python
    def test_service_restart_rejects_unknown_service(self):
        result = self.mod.restart_console_service("unknown", command_runner=lambda *_a, **_k: {"ok": True})
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "invalid_service")

    def test_service_restart_maps_face_to_systemctl(self):
        calls = []

        def fake_command(parts, **_kwargs):
            calls.append(parts)
            return {"ok": True, "code": "ok", "stdout": "", "stderr": ""}

        result = self.mod.restart_console_service("face", command_runner=fake_command)
        self.assertTrue(result["ok"])
        self.assertEqual(calls, [["systemctl", "restart", "smartlab-face"]])
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
```

Expected: missing `restart_console_service`.

- [ ] **Step 3: Implement service control and request handler**

Add:

```python
SERVICE_MAP = {
    "face": "smartlab-face",
    "web-console": "smartlab-web-console",
}


def restart_console_service(name, command_runner=run_command):
    service = SERVICE_MAP.get(str(name).strip())
    if not service:
        return {"ok": False, "code": "invalid_service", "error": "invalid service"}
    return command_runner(["systemctl", "restart", service], timeout=30)
```

Add a `SmartLabConsoleHandler` class that:

- Serves `/` and `/index.html` from `config.static_dir / "index.html"`.
- Serves `/static/styles.css` and `/static/app.js` with correct content types.
- Routes `GET /api/console/health` to `build_health`.
- Routes `GET /api/console/diagnostics` to `build_diagnostics`.
- Routes face event, image, people, preview, apply, announcements, and service restart endpoints to helpers from Tasks 3-5.
- Always responds to API failures with `error_response(..., code="request_failed")`.

Use this shape:

```python
def make_handler(config):
    class SmartLabConsoleHandler(BaseHTTPRequestHandler):
        server_version = "SmartLabWebConsole/0.1"

        def send_prepared(self, prepared):
            status, headers, body = prepared
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def send_json_payload(self, payload, status=200):
            self.send_prepared(json_response(payload, status=status))

        def send_api_error(self, exc, status=500, code="request_failed"):
            self.send_prepared(error_response(redact_secrets(exc), code=code, status=status))
```

Add:

```python
def run_server(config):
    handler = make_handler(config)
    server = ThreadingHTTPServer((config.host, config.port), handler)
    print(f"SmartLab Web console listening on http://{config.host}:{config.port}", flush=True)
    server.serve_forever()
```

Update `main()` to call `run_server(config)`.

- [ ] **Step 4: Run router tests and compile check**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
python -m py_compile orange-pi\web-console\smartlab_web_console.py
```

Expected: pass.

- [ ] **Step 5: Commit router and service controls**

```powershell
git add orange-pi\web-console\smartlab_web_console.py orange-pi\web-console\tests\test_smartlab_web_console.py
git commit -m "Add SmartLab web console HTTP routes"
```

---

### Task 7: Static Web Shell And Base Visual System

**Files:**
- Create: `orange-pi/web-console/static/index.html`
- Create: `orange-pi/web-console/static/styles.css`
- Create: `orange-pi/web-console/static/app.js`
- Modify: `orange-pi/web-console/tests/test_smartlab_web_console.py`

- [ ] **Step 1: Add failing static asset tests**

Append:

```python
    def test_static_shell_contains_required_sections(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("SmartLab 控制台", html)
        for section_id in ("overview", "faces", "announcements", "device", "diagnostics"):
            self.assertIn(f'id="{section_id}"', html)

    def test_css_uses_non_marketing_operational_layout(self):
        css = (MODULE_PATH.parents[0] / "static" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".status-bar", css)
        self.assertIn(".data-table", css)
        self.assertNotIn("hero", css.lower())
```

- [ ] **Step 2: Run tests and verify they fail**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
```

Expected: file-not-found failures for static files.

- [ ] **Step 3: Create `index.html`**

Create a single-page shell with these structural IDs and Chinese labels:

```html
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SmartLab 控制台</title>
  <link rel="stylesheet" href="/static/styles.css">
</head>
<body>
  <header class="status-bar">
    <div>
      <strong>SmartLab 控制台</strong>
      <span id="connectionStatus" class="badge badge-muted">连接中</span>
    </div>
    <div id="lastRefresh">尚未刷新</div>
  </header>
  <nav class="nav-tabs" aria-label="主导航">
    <button data-tab="overview" class="active">总览</button>
    <button data-tab="faces">人脸</button>
    <button data-tab="announcements">播报</button>
    <button data-tab="device">设备</button>
    <button data-tab="diagnostics">诊断</button>
  </nav>
  <main>
    <section id="overview" class="page active"></section>
    <section id="faces" class="page"></section>
    <section id="announcements" class="page"></section>
    <section id="device" class="page"></section>
    <section id="diagnostics" class="page"></section>
  </main>
  <template id="loadingTemplate"><div class="empty-state">正在加载</div></template>
  <script src="/static/app.js"></script>
</body>
</html>
```

- [ ] **Step 4: Create base CSS**

Add a restrained operational layout. Include these selectors:

```css
:root {
  color-scheme: light;
  --bg: #f5f7f9;
  --panel: #ffffff;
  --text: #16202a;
  --muted: #66717d;
  --line: #d9e0e7;
  --accent: #0f766e;
  --danger: #b42318;
  --warning: #b25e09;
  --ok: #1a7f37;
}

* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
  background: var(--bg);
  color: var(--text);
  letter-spacing: 0;
}
.status-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  min-height: 56px;
  padding: 10px 18px;
  border-bottom: 1px solid var(--line);
  background: var(--panel);
}
.nav-tabs {
  display: flex;
  gap: 6px;
  padding: 10px 18px;
  border-bottom: 1px solid var(--line);
  background: var(--panel);
}
.nav-tabs button,
.button {
  min-height: 34px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: #fff;
  color: var(--text);
  padding: 6px 10px;
  cursor: pointer;
}
.nav-tabs button.active,
.button.primary {
  border-color: var(--accent);
  background: var(--accent);
  color: #fff;
}
.page { display: none; padding: 16px 18px; }
.page.active { display: block; }
.grid { display: grid; gap: 12px; }
.overview-grid { grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); }
.panel {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 12px;
}
.badge {
  display: inline-flex;
  align-items: center;
  min-height: 22px;
  border-radius: 999px;
  padding: 2px 8px;
  font-size: 12px;
  white-space: nowrap;
}
.badge-ok { background: #e8f5ed; color: var(--ok); }
.badge-warning { background: #fff4e5; color: var(--warning); }
.badge-danger { background: #feeceb; color: var(--danger); }
.badge-muted { background: #eef2f6; color: var(--muted); }
.data-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
.data-table th,
.data-table td {
  border-bottom: 1px solid var(--line);
  padding: 8px;
  text-align: left;
  vertical-align: middle;
  overflow-wrap: anywhere;
}
.empty-state { color: var(--muted); padding: 18px; text-align: center; }
@media (max-width: 760px) {
  .status-bar { align-items: flex-start; flex-direction: column; }
  .nav-tabs { overflow-x: auto; }
}
```

- [ ] **Step 5: Create base JS**

Add tab switching and API helper:

```javascript
const state = {
  activeTab: "overview",
  health: null,
  events: [],
  people: [],
  queue: []
};

function qs(selector, root = document) {
  return root.querySelector(selector);
}

function qsa(selector, root = document) {
  return Array.from(root.querySelectorAll(selector));
}

async function apiJson(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Accept": "application/json", "Content-Type": "application/json" },
    ...options
  });
  const payload = await response.json();
  if (!response.ok || payload.ok === false) {
    throw new Error(payload.error || `请求失败: ${response.status}`);
  }
  return payload;
}

function setActiveTab(tab) {
  state.activeTab = tab;
  qsa(".nav-tabs button").forEach((button) => button.classList.toggle("active", button.dataset.tab === tab));
  qsa(".page").forEach((page) => page.classList.toggle("active", page.id === tab));
}

function initTabs() {
  qsa(".nav-tabs button").forEach((button) => {
    button.addEventListener("click", () => setActiveTab(button.dataset.tab));
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initTabs();
  setActiveTab("overview");
});
```

- [ ] **Step 6: Run static tests**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
```

Expected: pass.

- [ ] **Step 7: Commit static shell**

```powershell
git add orange-pi\web-console\static\index.html orange-pi\web-console\static\styles.css orange-pi\web-console\static\app.js orange-pi\web-console\tests\test_smartlab_web_console.py
git commit -m "Add SmartLab web console static shell"
```

---

### Task 8: Overview And Diagnostics UI

**Files:**
- Modify: `orange-pi/web-console/static/app.js`
- Modify: `orange-pi/web-console/static/index.html`
- Modify: `orange-pi/web-console/static/styles.css`

- [ ] **Step 1: Add Overview containers**

Replace the empty Overview and Diagnostics sections in `index.html`:

```html
<section id="overview" class="page active">
  <div class="toolbar">
    <button id="refreshHealth" class="button primary">刷新状态</button>
  </div>
  <div id="overviewGrid" class="grid overview-grid"></div>
  <div class="panel">
    <h2>最近事件</h2>
    <div id="recentEvents"></div>
  </div>
</section>
<section id="diagnostics" class="page">
  <div class="toolbar">
    <button id="refreshDiagnostics" class="button primary">生成诊断</button>
  </div>
  <pre id="diagnosticsOutput" class="log-box">尚未生成诊断</pre>
</section>
```

- [ ] **Step 2: Implement Overview rendering**

Add to `app.js`:

```javascript
function badge(status) {
  const cls = status === "ok" ? "badge-ok" : status === "down" ? "badge-danger" : "badge-warning";
  return `<span class="badge ${cls}">${status || "unknown"}</span>`;
}

function renderOverview(health) {
  const grid = qs("#overviewGrid");
  grid.innerHTML = [
    ["Orange Pi", health.orange_pi?.status || "ok", `IP: ${health.orange_pi?.ip || "-"}<br>运行: ${health.orange_pi?.uptime || "-"}`],
    ["Home Assistant", health.homeassistant?.status || "unknown", health.homeassistant?.url || "-"],
    ["人脸服务", health.face?.status || "unknown", `人员: ${health.face?.known_people ?? 0}<br>样本: ${health.face?.known_samples ?? 0}<br>未知事件: ${health.face?.unknown_events ?? 0}`],
    ["相机", health.face?.status || "unknown", `FPS: ${health.face?.camera_fps || "5"}<br>检测器: ${health.face?.detector?.backend || "-"}`]
  ].map(([title, status, body]) => `<article class="panel"><h2>${title} ${badge(status)}</h2><p>${body}</p></article>`).join("");
  qs("#connectionStatus").textContent = health.ok ? "正常" : "异常";
  qs("#connectionStatus").className = `badge ${health.ok ? "badge-ok" : "badge-danger"}`;
  qs("#lastRefresh").textContent = `刷新于 ${new Date().toLocaleString()}`;
}

async function refreshHealth() {
  try {
    const health = await apiJson("/api/console/health");
    state.health = health;
    renderOverview(health);
  } catch (error) {
    qs("#overviewGrid").innerHTML = `<div class="empty-state">状态获取失败：${error.message}</div>`;
  }
}

async function refreshDiagnostics() {
  const output = qs("#diagnosticsOutput");
  output.textContent = "正在生成诊断";
  try {
    output.textContent = JSON.stringify(await apiJson("/api/console/diagnostics"), null, 2);
  } catch (error) {
    output.textContent = `诊断失败：${error.message}`;
  }
}
```

Wire handlers in `DOMContentLoaded`:

```javascript
qs("#refreshHealth")?.addEventListener("click", refreshHealth);
qs("#refreshDiagnostics")?.addEventListener("click", refreshDiagnostics);
refreshHealth();
```

- [ ] **Step 3: Add log and toolbar CSS**

Add:

```css
.toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.log-box {
  min-height: 320px;
  max-height: 70vh;
  overflow: auto;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #101820;
  color: #d9f7e5;
}
```

- [ ] **Step 4: Run local server smoke check**

Run:

```powershell
python orange-pi\web-console\smartlab_web_console.py --host 127.0.0.1 --port 8088
```

Expected: server prints `SmartLab Web console listening on http://127.0.0.1:8088`.

In another shell, run:

```powershell
curl.exe http://127.0.0.1:8088/
curl.exe http://127.0.0.1:8088/api/console/health
```

Expected: first command returns HTML containing `SmartLab 控制台`; second command returns one JSON object.

- [ ] **Step 5: Commit Overview and Diagnostics UI**

```powershell
git add orange-pi\web-console\static\index.html orange-pi\web-console\static\styles.css orange-pi\web-console\static\app.js
git commit -m "Add web console overview and diagnostics UI"
```

---

### Task 9: Faces Workbench UI

**Files:**
- Modify: `orange-pi/web-console/static/index.html`
- Modify: `orange-pi/web-console/static/styles.css`
- Modify: `orange-pi/web-console/static/app.js`

- [ ] **Step 1: Add Faces layout**

Replace the Faces section:

```html
<section id="faces" class="page">
  <div class="toolbar">
    <div class="segmented" id="faceFilters">
      <button data-status="unknown" class="active">未知</button>
      <button data-status="known">已知</button>
      <button data-status="ignored">忽略</button>
      <button data-status="deleted">删除</button>
      <button data-status="all">全部</button>
    </div>
    <button id="refreshFaces" class="button primary">刷新人脸</button>
  </div>
  <div class="face-workbench">
    <div class="panel">
      <h2>事件</h2>
      <div id="faceEvents"></div>
    </div>
    <div class="panel">
      <h2>预览</h2>
      <div id="facePreview" class="face-preview empty-state">请选择事件</div>
    </div>
    <div class="panel">
      <h2>标注</h2>
      <label>已有人员<select id="existingPerson"></select></label>
      <label>新建人员<input id="newPerson" type="text" autocomplete="off"></label>
      <div class="action-grid">
        <button data-action="assign_existing" class="button primary">归入已有</button>
        <button data-action="create_person" class="button">新建人员</button>
        <button data-action="keep_unknown" class="button">保持未知</button>
        <button data-action="mark_false_positive" class="button">标为误检</button>
        <button data-action="delete_event" class="button danger">软删除</button>
      </div>
    </div>
  </div>
  <div class="panel">
    <h2>待提交队列</h2>
    <div id="annotationQueue"></div>
    <div class="toolbar">
      <button id="applyQueue" class="button primary">同步标注</button>
      <button id="clearQueue" class="button">清空队列</button>
    </div>
  </div>
</section>
```

- [ ] **Step 2: Add Faces CSS**

Add:

```css
.face-workbench {
  display: grid;
  grid-template-columns: minmax(260px, 1.1fr) minmax(280px, 1.2fr) minmax(240px, .9fr);
  gap: 12px;
}
.segmented {
  display: inline-flex;
  border: 1px solid var(--line);
  border-radius: 8px;
  overflow: hidden;
}
.segmented button {
  min-height: 34px;
  border: 0;
  border-right: 1px solid var(--line);
  background: #fff;
  padding: 6px 10px;
}
.segmented button:last-child { border-right: 0; }
.segmented button.active { background: var(--accent); color: #fff; }
.event-row {
  display: grid;
  grid-template-columns: 72px 1fr;
  gap: 8px;
  min-height: 76px;
  padding: 8px;
  border-bottom: 1px solid var(--line);
  cursor: pointer;
}
.event-row.active { background: #e8f3f2; }
.event-row img,
.face-preview img {
  display: block;
  width: 100%;
  border-radius: 6px;
  border: 1px solid var(--line);
  object-fit: cover;
}
.event-row img { height: 58px; }
.face-preview img { max-height: 55vh; object-fit: contain; background: #000; }
.action-grid {
  display: grid;
  gap: 8px;
  margin-top: 10px;
}
.button.danger { color: var(--danger); border-color: #f2b8b5; }
label { display: grid; gap: 4px; margin: 8px 0; }
input, select {
  min-height: 34px;
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 6px 8px;
}
@media (max-width: 980px) {
  .face-workbench { grid-template-columns: 1fr; }
}
```

- [ ] **Step 3: Implement Faces JS**

Add:

```javascript
function selectedEvent() {
  return state.events.find((event) => event.event_id === state.selectedEventId);
}

function renderPeople() {
  const select = qs("#existingPerson");
  select.innerHTML = state.people.map((person) => `<option value="${person.name}">${person.name} (${person.sample_count || 0})</option>`).join("");
}

function renderEvents() {
  const list = qs("#faceEvents");
  if (!state.events.length) {
    list.innerHTML = '<div class="empty-state">没有符合条件的人脸事件</div>';
    return;
  }
  list.innerHTML = state.events.map((event) => `
    <div class="event-row ${event.event_id === state.selectedEventId ? "active" : ""}" data-event-id="${event.event_id}">
      <img alt="人脸缩略图" src="/api/console/faces/events/${encodeURIComponent(event.event_id)}/thumb">
      <div>
        <strong>${event.name || "unknown"}</strong> ${badge(event.classification || "unknown")}
        <div>${event.timestamp || ""}</div>
        <div>置信度: ${Number(event.confidence || 0).toFixed(3)}</div>
      </div>
    </div>`).join("");
  qsa(".event-row", list).forEach((row) => row.addEventListener("click", () => selectFaceEvent(row.dataset.eventId)));
}

function selectFaceEvent(eventId) {
  state.selectedEventId = eventId;
  renderEvents();
  const event = selectedEvent();
  qs("#facePreview").innerHTML = event
    ? `<img alt="人脸事件大图" src="/api/console/faces/events/${encodeURIComponent(event.event_id)}/image"><p>${event.event_id}</p>`
    : "请选择事件";
}

function queueAnnotation(action) {
  const event = selectedEvent();
  if (!event) {
    alert("请选择一个人脸事件");
    return;
  }
  const person = action === "create_person" ? qs("#newPerson").value.trim() : qs("#existingPerson").value;
  if ((action === "assign_existing" || action === "create_person") && !person) {
    alert("请选择或输入人员名称");
    return;
  }
  state.queue.push({ event_id: event.event_id, action, person });
  renderQueue();
}

function renderQueue() {
  const box = qs("#annotationQueue");
  if (!state.queue.length) {
    box.innerHTML = '<div class="empty-state">队列为空</div>';
    return;
  }
  box.innerHTML = `<table class="data-table"><tbody>${state.queue.map((item) => `<tr><td>${item.event_id}</td><td>${item.action}</td><td>${item.person || "-"}</td></tr>`).join("")}</tbody></table>`;
}

async function refreshFaces() {
  const active = qs("#faceFilters button.active")?.dataset.status || "unknown";
  const [eventsPayload, peoplePayload] = await Promise.all([
    apiJson(`/api/console/faces/events?status=${encodeURIComponent(active)}&limit=50`),
    apiJson("/api/console/faces/people")
  ]);
  state.events = eventsPayload.events || [];
  state.people = peoplePayload.people || [];
  renderPeople();
  renderEvents();
  renderQueue();
}

async function applyQueue() {
  if (!state.queue.length) {
    return;
  }
  const payload = await apiJson("/api/console/faces/annotations/apply", {
    method: "POST",
    body: JSON.stringify({ items: state.queue })
  });
  const failedIds = new Set((payload.results || []).filter((item) => item.status !== "applied").map((item) => item.event_id));
  state.queue = state.queue.filter((item) => failedIds.has(item.event_id));
  renderQueue();
  await refreshFaces();
}
```

Wire handlers:

```javascript
qs("#refreshFaces")?.addEventListener("click", refreshFaces);
qsa("#faceFilters button").forEach((button) => {
  button.addEventListener("click", () => {
    qsa("#faceFilters button").forEach((item) => item.classList.toggle("active", item === button));
    refreshFaces();
  });
});
qsa("[data-action]").forEach((button) => button.addEventListener("click", () => queueAnnotation(button.dataset.action)));
qs("#applyQueue")?.addEventListener("click", applyQueue);
qs("#clearQueue")?.addEventListener("click", () => { state.queue = []; renderQueue(); });
```

- [ ] **Step 4: Run server and browser smoke verification**

Run:

```powershell
python orange-pi\web-console\smartlab_web_console.py --host 127.0.0.1 --port 8088
```

Open `http://127.0.0.1:8088` in the in-app browser. Verify:

- Faces tab fits without overlapping controls.
- Unknown/Known/All filters do not shift layout.
- Selecting an event updates the preview.
- Queue buttons are visible on desktop and mobile widths.

- [ ] **Step 5: Commit Faces UI**

```powershell
git add orange-pi\web-console\static\index.html orange-pi\web-console\static\styles.css orange-pi\web-console\static\app.js
git commit -m "Add web console face review workbench"
```

---

### Task 10: Announcements And Device UI

**Files:**
- Modify: `orange-pi/web-console/static/index.html`
- Modify: `orange-pi/web-console/static/styles.css`
- Modify: `orange-pi/web-console/static/app.js`

- [ ] **Step 1: Add Announcements and Device markup**

Replace sections:

```html
<section id="announcements" class="page">
  <div class="panel">
    <h2>默认播报</h2>
    <label>已知人员默认文案<input id="defaultKnownText" type="text"></label>
    <label><input id="strangerEnabled" type="checkbox"> 播报陌生人</label>
    <label>陌生人文案<input id="strangerText" type="text"></label>
    <div class="toolbar">
      <button id="loadAnnouncements" class="button">读取配置</button>
      <button id="saveAnnouncements" class="button primary">保存配置</button>
    </div>
  </div>
  <div class="panel">
    <h2>人员专属播报</h2>
    <div id="personAnnouncements"></div>
  </div>
</section>
<section id="device" class="page">
  <div class="grid overview-grid">
    <div class="panel"><h2>网络</h2><div id="networkSummary">等待刷新</div></div>
    <div class="panel"><h2>相机</h2><div>目标帧率：5 FPS</div></div>
    <div class="panel">
      <h2>服务</h2>
      <button class="button" data-service="face">重启人脸服务</button>
      <button class="button" data-service="web-console">重启 Web 控制台</button>
    </div>
  </div>
</section>
```

- [ ] **Step 2: Implement announcement JS**

Add:

```javascript
function renderAnnouncementConfig(config) {
  qs("#defaultKnownText").value = config.default_known_text || "欢迎回来";
  qs("#strangerEnabled").checked = Boolean(config.stranger_enabled);
  qs("#strangerText").value = config.stranger_text || "检测到陌生人";
  qs("#personAnnouncements").innerHTML = state.people.map((person) => {
    const custom = config.people?.[person.name]?.text || person.greeting || "";
    return `<label>${person.name}<input data-person-announcement="${person.name}" value="${custom}" placeholder="留空使用默认文案"></label>`;
  }).join("") || '<div class="empty-state">暂无已注册人员</div>';
}

async function loadAnnouncements() {
  const [configPayload, peoplePayload] = await Promise.all([
    apiJson("/api/console/announcements"),
    apiJson("/api/console/faces/people")
  ]);
  state.people = peoplePayload.people || [];
  state.announcements = configPayload.config || {};
  renderAnnouncementConfig(state.announcements);
}

async function saveAnnouncements() {
  const people = {};
  qsa("[data-person-announcement]").forEach((input) => {
    const text = input.value.trim();
    if (text) {
      people[input.dataset.personAnnouncement] = { enabled: true, text };
    }
  });
  await apiJson("/api/console/announcements", {
    method: "POST",
    body: JSON.stringify({
      default_known_text: qs("#defaultKnownText").value.trim(),
      stranger_enabled: qs("#strangerEnabled").checked,
      stranger_text: qs("#strangerText").value.trim(),
      people
    })
  });
  await loadAnnouncements();
}
```

Wire:

```javascript
qs("#loadAnnouncements")?.addEventListener("click", loadAnnouncements);
qs("#saveAnnouncements")?.addEventListener("click", saveAnnouncements);
```

- [ ] **Step 3: Implement service restart handlers**

Add:

```javascript
async function restartService(serviceName) {
  if (!confirm(`确认重启 ${serviceName} 服务？`)) {
    return;
  }
  await apiJson(`/api/console/services/${encodeURIComponent(serviceName)}/restart`, { method: "POST", body: "{}" });
  await refreshHealth();
}

qsa("[data-service]").forEach((button) => button.addEventListener("click", () => restartService(button.dataset.service)));
```

- [ ] **Step 4: Browser verify announcement and device pages**

Run the local server and verify:

- Announcement inputs fit on desktop and mobile.
- Stranger toggle is visible and readable.
- Person-specific inputs appear when people API returns data.
- Restart buttons ask for confirmation before making the request.

- [ ] **Step 5: Commit Announcements and Device UI**

```powershell
git add orange-pi\web-console\static\index.html orange-pi\web-console\static\styles.css orange-pi\web-console\static\app.js
git commit -m "Add web console announcements and device controls"
```

---

### Task 11: systemd Unit, Shortcut Helper, Ignore Rules, And Docs

**Files:**
- Create: `orange-pi/web-console/smartlab-web-console.service`
- Create: `tools/create_smartlab_web_shortcut.ps1`
- Modify: `.gitignore`
- Modify: `docs/hardware/orange-pi-face-hub.md`

- [ ] **Step 1: Create systemd unit**

Create `orange-pi/web-console/smartlab-web-console.service`:

```ini
[Unit]
Description=SmartLab Web Console
After=network-online.target smartlab-face.service
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/smartlab-web-console
Environment=SMARTLAB_CONSOLE_HOST=0.0.0.0
Environment=SMARTLAB_CONSOLE_PORT=8080
Environment=SMARTLAB_FACE_API=http://127.0.0.1:5000
Environment=SMARTLAB_HA_BASE=http://127.0.0.1:8123
Environment=SMARTLAB_ANNOUNCEMENTS_CONFIG=/etc/smartlab/announcements.json
ExecStart=/usr/bin/python3 /opt/smartlab-web-console/smartlab_web_console.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

- [ ] **Step 2: Create Windows shortcut helper**

Create `tools/create_smartlab_web_shortcut.ps1`:

```powershell
param(
    [string]$Url = "http://192.168.10.55:8080",
    [string]$Name = "SmartLab Web Console"
)

$desktop = [Environment]::GetFolderPath("Desktop")
$shortcutPath = Join-Path $desktop "$Name.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $Url
$shortcut.WorkingDirectory = $desktop
$shortcut.Description = "Open SmartLab Web Console"
$shortcut.Save()
Write-Host "Created shortcut: $shortcutPath -> $Url"
```

- [ ] **Step 3: Update `.gitignore`**

Add entries if they are not present:

```gitignore
web-console-cache/
web-console-diagnostics/
*.web-console.json
```

- [ ] **Step 4: Update Orange Pi docs**

Append to `docs/hardware/orange-pi-face-hub.md`:

```markdown
## Web Console

The SmartLab Web console runs on Orange Pi port `8080`.

```sh
sudo mkdir -p /opt/smartlab-web-console/static
sudo cp orange-pi/web-console/smartlab_web_console.py /opt/smartlab-web-console/
sudo cp orange-pi/web-console/static/index.html /opt/smartlab-web-console/static/
sudo cp orange-pi/web-console/static/styles.css /opt/smartlab-web-console/static/
sudo cp orange-pi/web-console/static/app.js /opt/smartlab-web-console/static/
sudo cp orange-pi/web-console/smartlab-web-console.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now smartlab-web-console
```

Open from a LAN browser:

```text
http://192.168.10.55:8080
```

Create the Windows desktop shortcut:

```powershell
powershell -ExecutionPolicy Bypass -File tools\create_smartlab_web_shortcut.ps1 -Url http://192.168.10.55:8080
```

The Web console is the daily UI. Use serial recovery only when WiFi, IP, or the Web console service is unavailable.
```

- [ ] **Step 5: Run docs and compile checks**

Run:

```powershell
python -m py_compile orange-pi\web-console\smartlab_web_console.py
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
```

Expected: pass.

- [ ] **Step 6: Commit deployment assets and docs**

```powershell
git add orange-pi\web-console\smartlab-web-console.service tools\create_smartlab_web_shortcut.ps1 .gitignore docs\hardware\orange-pi-face-hub.md
git commit -m "Document SmartLab web console deployment"
```

---

### Task 12: End-To-End Verification And Orange Pi Deployment

**Files:**
- Verify: all files from previous tasks.
- Modify only if verification finds a defect.

- [ ] **Step 1: Run full local regression**

Run:

```powershell
python -m unittest discover -s orange-pi\web-console\tests -p "test_*.py"
python -m unittest discover -s rk1126b\face-recognition\tests -p "test_*.py"
python -m unittest tools.tests.test_smartlab_face_client tools.tests.test_smartlab_serial_gui tools.tests.test_smartlab_serial_console
python -m py_compile orange-pi\web-console\smartlab_web_console.py rk1126b\face-recognition\smartlab_face_node.py tools\smartlab_face_client.py tools\smartlab_serial_gui.py tools\smartlab_serial_console.py
```

Expected: all tests pass and compile checks return no output.

- [ ] **Step 2: Browser verification**

Start local console:

```powershell
python orange-pi\web-console\smartlab_web_console.py --host 127.0.0.1 --port 8088
```

Open `http://127.0.0.1:8088` in the in-app browser and verify:

- Overview loads without overlap at desktop width.
- Overview remains readable at mobile width.
- Faces tab filters, event selection, preview, and queue are visible.
- Announcements tab edits default, stranger, and per-person text.
- Device restart buttons require confirmation.
- Diagnostics renders redacted JSON text.

- [ ] **Step 3: Deploy to Orange Pi**

Copy files to Orange Pi at `192.168.10.55`:

```powershell
ssh orangepi@192.168.10.55 "mkdir -p /tmp/smartlab-web-console/static"
scp orange-pi\web-console\smartlab_web_console.py orangepi@192.168.10.55:/tmp/smartlab-web-console/
scp orange-pi\web-console\static\index.html orangepi@192.168.10.55:/tmp/smartlab-web-console/static/
scp orange-pi\web-console\static\styles.css orangepi@192.168.10.55:/tmp/smartlab-web-console/static/
scp orange-pi\web-console\static\app.js orangepi@192.168.10.55:/tmp/smartlab-web-console/static/
scp orange-pi\web-console\smartlab-web-console.service orangepi@192.168.10.55:/tmp/smartlab-web-console/
```

Install on Orange Pi:

```powershell
ssh orangepi@192.168.10.55 "sudo mkdir -p /opt/smartlab-web-console && sudo cp -r /tmp/smartlab-web-console/* /opt/smartlab-web-console/ && sudo cp /tmp/smartlab-web-console/smartlab-web-console.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now smartlab-web-console"
```

- [ ] **Step 4: Verify on Orange Pi**

Run:

```powershell
curl.exe http://192.168.10.55:8080/api/console/health
curl.exe http://192.168.10.55:8080/api/console/faces/events?status=all^&limit=5
curl.exe http://192.168.10.55:8080/api/console/announcements
```

Expected:

- Health JSON contains `"ok"`.
- Events JSON contains one object with `"events"` when face API is reachable.
- Announcements JSON contains `"default_known_text"` and `"stranger_enabled"`.

- [ ] **Step 5: Create desktop shortcut**

Run:

```powershell
powershell -ExecutionPolicy Bypass -File tools\create_smartlab_web_shortcut.ps1 -Url http://192.168.10.55:8080
```

Expected: desktop shortcut named `SmartLab Web Console.lnk` opens the Web console.

- [ ] **Step 6: Final commit for verification fixes**

If Step 1-5 required fixes, commit them:

```powershell
git status --short
git add orange-pi\web-console rk1126b\face-recognition\smartlab_face_node.py rk1126b\face-recognition\tests\test_smartlab_face_node.py docs\hardware\orange-pi-face-hub.md tools\create_smartlab_web_shortcut.ps1 .gitignore
git commit -m "Verify SmartLab web console on Orange Pi"
```

If no files changed, do not create an empty commit.

---

## Final Acceptance Criteria

- `http://192.168.10.55:8080` opens the SmartLab Web console from a LAN browser.
- Overview shows Orange Pi, Home Assistant, face service, camera FPS, detector backend, and recent event health.
- Faces page lists known and unknown events, displays timestamped images, and can queue and apply annotations.
- Announcements page manages default known-person text, per-person text, and the stranger announcement toggle.
- Device page can restart allow-listed services with confirmation.
- Diagnostics page returns redacted JSON and never exposes WiFi passwords, Home Assistant passwords, tokens, face images, or embeddings.
- Existing serial and Tkinter tests still pass, preserving the fallback tools while Web becomes the daily UI.

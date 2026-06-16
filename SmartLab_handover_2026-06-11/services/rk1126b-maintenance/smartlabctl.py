#!/usr/bin/env python3
"""SmartLab RK1126B serial maintenance command.

This tool is intentionally dependency-light so it can run on the Buildroot
image over a UART rescue shell. JSON output is the contract consumed by the PC
serial console.
"""

import argparse
import base64
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


SMARTLAB_DIR = Path("/etc/smartlab")
WPA_CONF = Path("/etc/wpa_supplicant.conf")
WIFI_INIT = Path("/etc/init.d/S41smartlab-wifi")
AUDIO_ENV = SMARTLAB_DIR / "audio.env"
FACE_ENV = SMARTLAB_DIR / "face.env"
FACE_DIR = Path("/opt/smartlab-face")
VOICE_DIR = Path("/opt/smartlab-voice")
FACE_SCRIPT = FACE_DIR / "smartlab_face_node.py"
AUDIO_INIT = VOICE_DIR / "audio-init.sh"
VOICE_BRIDGE = VOICE_DIR / "smartlab_mqtt_audio_bridge.py"
FACE_LOG = Path("/tmp/smartlab-face.log")
VOICE_LOG = Path("/tmp/smartlab-voice.log")
FACE_API_BASE = os.environ.get("FACE_API_BASE", "http://127.0.0.1:5000")

SECRET_KEYS = {"password", "passwd", "psk", "token", "ha_token", "authorization", "secret"}
FACE_ANNOTATION_ACTIONS = {"assign_existing", "create_person", "reassign", "keep_unknown", "delete_event", "mark_false_positive"}


class CommandResult:
    def __init__(self, args, returncode, stdout="", stderr=""):
        self.args = args
        self.returncode = int(returncode)
        self.stdout = stdout or ""
        self.stderr = stderr or ""

    @property
    def ok(self):
        return self.returncode == 0

    def as_dict(self):
        return {
            "args": self.args,
            "returncode": self.returncode,
            "ok": self.ok,
            "stdout": self.stdout.strip(),
            "stderr": self.stderr.strip(),
        }


def run_command(args, timeout=8):
    try:
        completed = subprocess.run(
            list(args),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
        )
        return CommandResult(args, completed.returncode, completed.stdout, completed.stderr)
    except FileNotFoundError as exc:
        return CommandResult(args, 127, "", str(exc))
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout if isinstance(exc.stdout, str) else ""
        stderr = exc.stderr if isinstance(exc.stderr, str) else ""
        return CommandResult(args, 124, stdout, stderr or "command timed out")


def sanitize(value):
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if str(key).lower() in SECRET_KEYS:
                cleaned[key] = "***"
            else:
                cleaned[key] = sanitize(item)
        return cleaned
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize(item) for item in value]
    return value


def emit(payload, json_mode=True):
    payload = sanitize(payload)
    if json_mode:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if payload.get("ok", True) else 1


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def write_text(path, content, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    try:
        os.chmod(str(path), mode)
    except OSError:
        pass


def shell_quote(value):
    return shlex.quote(str(value))


def wpa_quote(value):
    text = str(value)
    return text.replace("\\", "\\\\").replace('"', '\\"')


def build_wpa_supplicant_config(ssid, password):
    return (
        "ctrl_interface=/var/run/wpa_supplicant\n"
        "update_config=1\n"
        "country=CN\n"
        "\n"
        "network={\n"
        f'    ssid="{wpa_quote(ssid)}"\n'
        f'    psk="{wpa_quote(password)}"\n'
        "}\n"
    )


def _unquote_wpa(value):
    text = value.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        text = text[1:-1]
    return text.replace('\\"', '"').replace("\\\\", "\\")


def parse_wifi_config(content):
    match = re.search(r"^\s*ssid\s*=\s*(.+?)\s*$", content, re.MULTILINE)
    return {"ssid": _unquote_wpa(match.group(1))} if match else {"ssid": ""}


def build_wifi_init_script(ip=None, gateway=None, dns=None, interface="wlan0"):
    static_lines = []
    if ip:
        static_lines.extend(
            [
                f"    ip addr flush dev {shell_quote(interface)} 2>/dev/null || true",
                f"    ip addr add {shell_quote(ip)} dev {shell_quote(interface)}",
            ]
        )
        if gateway:
            static_lines.append(f"    ip route replace default via {shell_quote(gateway)} dev {shell_quote(interface)}")
        if dns:
            static_lines.append(f"    printf 'nameserver %s\\n' {shell_quote(dns)} > /etc/resolv.conf")
    else:
        static_lines.append(f"    udhcpc -i {shell_quote(interface)} -q -t 5 >/tmp/smartlab-wifi-udhcpc.log 2>&1 || true")

    static_body = "\n".join(static_lines)
    return f"""#!/bin/sh

IFACE="${{SMARTLAB_WIFI_IFACE:-{interface}}}"
WPA_CONF="${{SMARTLAB_WPA_CONF:-/etc/wpa_supplicant.conf}}"

case "$1" in
  start)
    ip link set "$IFACE" up 2>/dev/null || true
    killall wpa_supplicant 2>/dev/null || true
    wpa_supplicant -B -i "$IFACE" -c "$WPA_CONF" >/tmp/smartlab-wifi-wpa.log 2>&1 || true
{static_body}
    ;;
  stop)
    killall wpa_supplicant 2>/dev/null || true
    killall udhcpc 2>/dev/null || true
    ;;
  restart|reload)
    "$0" stop
    sleep 1
    "$0" start
    ;;
  *)
    echo "Usage: $0 {{start|stop|restart}}"
    exit 1
    ;;
esac
"""


def parse_ip_addr(output):
    match = re.search(r"\binet\s+([0-9.]+/\d+)", output)
    return match.group(1) if match else ""


def parse_default_gateway(output):
    match = re.search(r"^default\s+via\s+(\S+)", output, re.MULTILINE)
    return match.group(1) if match else ""


def parse_iw_link(output):
    if "Not connected" in output:
        return {"connected": False, "ssid": ""}
    ssid = ""
    match = re.search(r"^\s*SSID:\s*(.+)$", output, re.MULTILINE)
    if match:
        ssid = match.group(1).strip()
    return {"connected": bool(ssid), "ssid": ssid}


def command_exists(name):
    return shutil.which(name) is not None


def load_env(path):
    values = {}
    for line in read_text(path).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, raw = stripped.split("=", 1)
        values[key.strip()] = raw.strip().strip('"').strip("'")
    return values


def write_env(path, values):
    lines = ["# SmartLab managed file"]
    for key in sorted(values):
        lines.append(f'{key}="{wpa_quote(values[key])}"')
    write_text(path, "\n".join(lines) + "\n", 0o600)


def wifi_show():
    ip_result = run_command(["ip", "-4", "addr", "show", "wlan0"])
    route_result = run_command(["ip", "route", "show", "default"])
    iw_result = run_command(["iw", "dev", "wlan0", "link"]) if command_exists("iw") else CommandResult(["iw"], 127, "", "iw not found")
    parsed_conf = parse_wifi_config(read_text(WPA_CONF))
    link = parse_iw_link(iw_result.stdout)
    return {
        "configured_ssid": parsed_conf.get("ssid", ""),
        "connected": link.get("connected", False),
        "ssid": link.get("ssid") or parsed_conf.get("ssid", ""),
        "ip": parse_ip_addr(ip_result.stdout),
        "gateway": parse_default_gateway(route_result.stdout),
        "dns": read_text("/etc/resolv.conf").strip(),
        "commands": {
            "ip_addr": ip_result.as_dict(),
            "ip_route": route_result.as_dict(),
            "iw_link": iw_result.as_dict(),
        },
    }


def wifi_set(args):
    write_text(WPA_CONF, build_wpa_supplicant_config(args.ssid, args.password), 0o600)
    script = build_wifi_init_script(ip=args.ip, gateway=args.gateway, dns=args.dns, interface=args.interface)
    write_text(WIFI_INIT, script, 0o755)
    return {
        "ok": True,
        "changed": ["wpa_supplicant", "wifi_init"],
        "wifi": {"ssid": args.ssid, "ip": args.ip or "dhcp", "gateway": args.gateway or "", "dns": args.dns or ""},
    }


def wifi_restart():
    if WIFI_INIT.exists():
        result = run_command([str(WIFI_INIT), "restart"], timeout=20)
    else:
        result = CommandResult([str(WIFI_INIT), "restart"], 127, "", "wifi init script not found")
    time.sleep(2)
    return {"ok": result.ok, "restart": result.as_dict(), "wifi": wifi_show()}


def process_lines():
    result = run_command(["ps"])
    return result.stdout.splitlines()


def process_cmdline_entries():
    entries = []
    proc = Path("/proc")
    if not proc.exists():
        return entries
    for path in proc.iterdir():
        if not path.name.isdigit():
            continue
        try:
            raw = (path / "cmdline").read_bytes()
        except OSError:
            continue
        text = raw.replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
        if text:
            entries.append((int(path.name), text))
    return entries


def process_cmdlines():
    return [cmdline for _pid, cmdline in process_cmdline_entries()]


def process_running(pattern):
    for line in process_lines() + process_cmdlines():
        if pattern in line and "smartlabctl" not in line:
            return True
    return False


def face_health():
    try:
        with urllib.request.urlopen("http://127.0.0.1:5000/api/health", timeout=2) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return {"ok": True, "http_status": resp.status, "body": json.loads(body)}
    except (OSError, ValueError, urllib.error.URLError) as exc:
        return {"ok": False, "error": str(exc)}


def service_status_one(name):
    if name == "face":
        health = face_health()
        return {
            "running": process_running("smartlab_face_node.py") or bool(health.get("ok")),
            "health": health,
            "log_tail": tail_file(FACE_LOG),
        }
    if name == "audio":
        return {
            "audio_init": Path("/tmp/smartlab-audio-init.log").exists(),
            "pactl": run_command(["pactl", "info"]).as_dict() if command_exists("pactl") else {"ok": False, "stderr": "pactl not found"},
            "log_tail": tail_file("/tmp/smartlab-audio-init.log"),
        }
    if name == "voice":
        return {
            "running": process_running("wyoming")
            or process_running("/opt/smartlab-voice/start.sh")
            or process_running("smartlab_mqtt_audio_bridge.py"),
            "log_tail": tail_file(VOICE_LOG),
        }
    return {"error": f"unknown service {name}"}


def has_systemctl():
    return command_exists("systemctl") and run_command(["systemctl", "--version"], timeout=3).ok


def kill_pattern(pattern):
    killed = []
    for line in process_lines():
        if pattern not in line or "smartlabctl" in line:
            continue
        parts = line.split()
        if len(parts) < 1:
            continue
        try:
            pid = int(parts[0])
            os.kill(pid, signal.SIGTERM)
            killed.append(pid)
        except (OSError, ValueError):
            continue
    for pid, cmdline in process_cmdline_entries():
        if pattern not in cmdline or "smartlabctl" in cmdline or pid in killed:
            continue
        try:
            os.kill(pid, signal.SIGTERM)
            killed.append(pid)
        except OSError:
            continue
    return killed


def start_face():
    env = os.environ.copy()
    env.update(load_env(FACE_ENV))
    env.setdefault("DATA_DIR", "/opt/smartlab-face/data")
    env.setdefault("MODEL_DIR", "/opt/smartlab-face/models")
    env.setdefault("CAMERA_DEVICE", "/dev/video52")
    env.setdefault("FACE_PORT", "5000")
    if not FACE_SCRIPT.exists():
        return CommandResult([str(FACE_SCRIPT)], 127, "", "face script not found")
    log = open(str(FACE_LOG), "ab")
    try:
        subprocess.Popen(
            ["/usr/bin/python3", str(FACE_SCRIPT)],
            cwd=str(FACE_DIR),
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            close_fds=True,
        )
    finally:
        log.close()
    return CommandResult(["start_face"], 0, "started", "")


def start_voice():
    start_script = VOICE_DIR / "start.sh"
    if not start_script.exists():
        return CommandResult([str(start_script)], 127, "", "voice start script not found")
    log = open(str(VOICE_LOG), "ab")
    try:
        subprocess.Popen(["/bin/sh", str(start_script)], cwd=str(VOICE_DIR), stdout=log, stderr=subprocess.STDOUT, close_fds=True)
    finally:
        log.close()
    return CommandResult(["start_voice"], 0, "started", "")


def restart_service_one(name):
    if name == "audio":
        if Path("/etc/init.d/S42smartlab-audio").exists():
            return run_command(["/etc/init.d/S42smartlab-audio", "restart"], timeout=20)
        if AUDIO_INIT.exists():
            env = os.environ.copy()
            env.update(load_env(AUDIO_ENV))
            try:
                completed = subprocess.run(
                    ["/bin/sh", str(AUDIO_INIT)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    env=env,
                    timeout=20,
                    check=False,
                )
                return CommandResult([str(AUDIO_INIT)], completed.returncode, completed.stdout, completed.stderr)
            except subprocess.TimeoutExpired:
                return CommandResult([str(AUDIO_INIT)], 124, "", "audio init timed out")
        return CommandResult(["audio"], 127, "", "audio init not found")

    if name == "face":
        if has_systemctl():
            result = run_command(["systemctl", "restart", "smartlab-face.service"], timeout=20)
            if result.ok:
                return result
        kill_pattern("smartlab_face_node.py")
        time.sleep(1)
        return start_face()

    if name == "voice":
        if has_systemctl():
            result = run_command(["systemctl", "restart", "smartlab-voice.service"], timeout=20)
            if result.ok:
                return result
        kill_pattern("/opt/smartlab-voice/start.sh")
        kill_pattern("wyoming")
        kill_pattern("smartlab_mqtt_audio_bridge.py")
        time.sleep(1)
        return start_voice()

    return CommandResult([name], 2, "", f"unknown service {name}")


def service_status(module):
    names = ["face", "audio", "voice"] if module == "all" else [module]
    return {"ok": True, "services": {name: service_status_one(name) for name in names}}


def service_restart(module):
    names = ["face", "audio", "voice"] if module == "all" else [module]
    results = {name: restart_service_one(name).as_dict() for name in names}
    return {"ok": all(item["ok"] for item in results.values()), "restarted": results, "services": service_status(module)["services"]}


def audio_set(args):
    env = load_env(AUDIO_ENV)
    if args.sink_volume:
        env["SINK_VOLUME"] = args.sink_volume
    if args.mic_volume:
        env["MIC_VOLUME"] = args.mic_volume
    if args.capture is not None:
        if args.capture < 0 or args.capture > 60:
            return {"ok": False, "error": "capture must be between 0 and 60"}
        env["C930E_CAPTURE"] = str(args.capture)
    write_env(AUDIO_ENV, env)
    restart = restart_service_one("audio")
    return {"ok": restart.ok, "audio": env, "restart": restart.as_dict()}


def face_set(args):
    env = load_env(FACE_ENV)
    if args.threshold is not None:
        env["SIMILARITY_THRESHOLD"] = str(args.threshold)
    if getattr(args, "detector_threshold", None) is not None:
        env["FACE_DETECTOR_THRESHOLD"] = str(args.detector_threshold)
        env["FACE_MIN_DETECTOR_CONFIDENCE"] = str(args.detector_threshold)
    if getattr(args, "min_face_size", None) is not None:
        if args.min_face_size < 0:
            return {"ok": False, "error": "min-face-size must be >= 0"}
        env["FACE_MIN_FACE_WIDTH"] = str(args.min_face_size)
        env["FACE_MIN_FACE_HEIGHT"] = str(args.min_face_size)
    if getattr(args, "min_blur", None) is not None:
        if args.min_blur < 0:
            return {"ok": False, "error": "min-blur must be >= 0"}
        env["FACE_MIN_BLUR_SCORE"] = str(args.min_blur)
    if getattr(args, "brightness_min", None) is not None:
        env["FACE_MIN_BRIGHTNESS"] = str(args.brightness_min)
    if getattr(args, "brightness_max", None) is not None:
        env["FACE_MAX_BRIGHTNESS"] = str(args.brightness_max)
    if args.poll is not None:
        env["FACE_POLL"] = str(args.poll)
    if args.poll_interval is not None:
        env["POLL_INTERVAL"] = str(args.poll_interval)
    if args.ha_webhook is not None:
        env["HA_WEBHOOK"] = args.ha_webhook
    if args.ha_token is not None:
        env["HA_TOKEN"] = args.ha_token
    write_env(FACE_ENV, env)
    restart = restart_service_one("face")
    return {"ok": restart.ok, "face": env, "restart": restart.as_dict()}


def face_api_url(path, query=None):
    base = FACE_API_BASE.rstrip("/")
    url = base + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    return url


def face_api_json(path, method="GET", payload=None, query=None, timeout=10):
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(face_api_url(path, query=query), data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return json.loads(body) if body else {"ok": True}
    except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return {"ok": False, "error": "face api unavailable"}


def face_api_bytes(path, timeout=10):
    request = urllib.request.Request(face_api_url(path), headers={"Accept": "image/jpeg"}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "application/octet-stream")
            return True, content_type, response.read()
    except (OSError, urllib.error.URLError, TimeoutError):
        return False, "", b""


def face_events(args):
    return face_api_json("/api/faces/events", query={"status": args.status, "limit": str(args.limit)})


def face_people(_args):
    return face_api_json("/api/faces/people")


def face_announcement_show(_args):
    return face_api_json("/api/faces/announcement-config")


def face_announcement_set(args):
    payload = {}
    if args.known_text is not None:
        payload["known_spoken_text"] = args.known_text
    if args.unknown_enabled is not None:
        payload["unknown_spoken_enabled"] = str(args.unknown_enabled) == "1"
    if args.unknown_text is not None:
        payload["unknown_spoken_text"] = args.unknown_text
    return face_api_json("/api/faces/announcement-config", method="POST", payload=payload)


def face_person_announcement_set(args):
    return face_api_json(
        "/api/faces/people/announcement",
        method="POST",
        payload={"person": args.person, "greeting": args.text},
    )


def face_thumb(args):
    ok, content_type, body = face_api_bytes(f"/api/faces/events/{urllib.parse.quote(args.event_id)}/thumb")
    if not ok:
        return {"ok": False, "error": "face api unavailable", "event_id": args.event_id}
    return {"ok": True, "event_id": args.event_id, "mime": content_type, "image_base64": base64.b64encode(body).decode("ascii")}


def annotation_item_from_args(args):
    item = {"event_id": args.event_id, "action": args.action}
    if getattr(args, "person", ""):
        item["person"] = args.person
    if getattr(args, "greeting", ""):
        item["greeting"] = args.greeting
    return item


def face_annotate(args):
    return face_api_json("/api/faces/annotations/apply", method="POST", payload={"items": [annotation_item_from_args(args)]})


def face_apply(args):
    if args.items_json:
        try:
            items = json.loads(args.items_json)
        except json.JSONDecodeError as exc:
            return {"ok": False, "error": str(exc)}
    else:
        items = []
    if not isinstance(items, list):
        return {"ok": False, "error": "items-json must decode to a list"}
    return face_api_json("/api/faces/annotations/apply", method="POST", payload={"items": items})


def face_reload(_args):
    restart = restart_service_one("face")
    return {"ok": restart.ok, "restart": restart.as_dict(), "services": service_status("face")["services"]}


def list_video_devices():
    if command_exists("v4l2-ctl"):
        result = run_command(["v4l2-ctl", "--list-devices"])
        return result.as_dict()
    return {"ok": False, "stderr": "v4l2-ctl not found"}


def list_audio_devices():
    result = run_command(["arecord", "-l"]) if command_exists("arecord") else CommandResult(["arecord", "-l"], 127, "", "arecord not found")
    return result.as_dict()


def bluetooth_status():
    env = load_env(AUDIO_ENV)
    bt_mac = env.get("BT_MAC", os.environ.get("BT_MAC", "5A:50:05:95:B5:A5"))
    if command_exists("bluetoothctl"):
        return run_command(["bluetoothctl", "info", bt_mac]).as_dict()
    return {"ok": False, "stderr": "bluetoothctl not found"}


def cpu_memory_disk():
    loadavg = read_text("/proc/loadavg").strip()
    meminfo = read_text("/proc/meminfo")
    mem_total = re.search(r"^MemTotal:\s+(.+)$", meminfo, re.MULTILINE)
    mem_available = re.search(r"^MemAvailable:\s+(.+)$", meminfo, re.MULTILINE)
    disk = run_command(["df", "-h", "/"]).as_dict()
    return {
        "loadavg": loadavg,
        "mem_total": mem_total.group(1) if mem_total else "",
        "mem_available": mem_available.group(1) if mem_available else "",
        "disk": disk,
    }


def tail_file(path, lines=20):
    content = read_text(path)
    if not content:
        return ""
    return "\n".join(content.splitlines()[-lines:])


def status_payload():
    return {
        "ok": True,
        "wifi": wifi_show(),
        "camera": list_video_devices(),
        "microphone": list_audio_devices(),
        "bluetooth": bluetooth_status(),
        "services": service_status("all")["services"],
        "system": cpu_memory_disk(),
        "logs": {
            "face": str(FACE_LOG),
            "audio": "/tmp/smartlab-audio-init.log",
            "voice": str(VOICE_LOG),
        },
    }


def diag_payload():
    payload = status_payload()
    payload["diag"] = {
        "wpa_conf": str(WPA_CONF),
        "wifi_init": str(WIFI_INIT),
        "audio_env": str(AUDIO_ENV),
        "face_env": str(FACE_ENV),
        "face_log_tail": tail_file(FACE_LOG, 40),
        "audio_log_tail": tail_file("/tmp/smartlab-audio-init.log", 40),
        "voice_log_tail": tail_file(VOICE_LOG, 40),
    }
    return payload


def add_json_flag(parser):
    parser.add_argument("--json", action="store_true", help="emit one JSON object")


def build_parser():
    parser = argparse.ArgumentParser(description="SmartLab RK1126B maintenance command")
    subparsers = parser.add_subparsers(dest="command", required=True)

    status = subparsers.add_parser("status")
    add_json_flag(status)

    diag = subparsers.add_parser("diag")
    add_json_flag(diag)

    wifi = subparsers.add_parser("wifi")
    wifi_sub = wifi.add_subparsers(dest="wifi_command", required=True)
    wifi_show_parser = wifi_sub.add_parser("show")
    add_json_flag(wifi_show_parser)
    wifi_set_parser = wifi_sub.add_parser("set")
    wifi_set_parser.add_argument("--ssid", required=True)
    wifi_set_parser.add_argument("--password", required=True)
    wifi_set_parser.add_argument("--ip", default="")
    wifi_set_parser.add_argument("--gateway", default="")
    wifi_set_parser.add_argument("--dns", default="")
    wifi_set_parser.add_argument("--interface", default="wlan0")
    add_json_flag(wifi_set_parser)
    wifi_restart_parser = wifi_sub.add_parser("restart")
    add_json_flag(wifi_restart_parser)

    service = subparsers.add_parser("service")
    service_sub = service.add_subparsers(dest="service_command", required=True)
    for action in ("status", "restart"):
        action_parser = service_sub.add_parser(action)
        action_parser.add_argument("module", choices=["face", "audio", "voice", "all"])
        add_json_flag(action_parser)

    audio = subparsers.add_parser("audio")
    audio_sub = audio.add_subparsers(dest="audio_command", required=True)
    audio_set_parser = audio_sub.add_parser("set")
    audio_set_parser.add_argument("--sink-volume", default="")
    audio_set_parser.add_argument("--mic-volume", default="")
    audio_set_parser.add_argument("--capture", type=int)
    add_json_flag(audio_set_parser)

    face = subparsers.add_parser("face")
    face_sub = face.add_subparsers(dest="face_command", required=True)
    face_set_parser = face_sub.add_parser("set")
    face_set_parser.add_argument("--threshold", type=float)
    face_set_parser.add_argument("--detector-threshold", type=float)
    face_set_parser.add_argument("--min-face-size", type=int)
    face_set_parser.add_argument("--min-blur", type=float)
    face_set_parser.add_argument("--brightness-min", type=float)
    face_set_parser.add_argument("--brightness-max", type=float)
    face_set_parser.add_argument("--poll", type=int, choices=[0, 1])
    face_set_parser.add_argument("--poll-interval", type=float)
    face_set_parser.add_argument("--ha-webhook")
    face_set_parser.add_argument("--ha-token")
    add_json_flag(face_set_parser)
    face_events_parser = face_sub.add_parser("events")
    face_events_parser.add_argument("--status", choices=["all", "known", "unknown", "corrected", "ignored", "deleted", "false_positive"], default="all")
    face_events_parser.add_argument("--limit", type=int, default=20)
    add_json_flag(face_events_parser)
    face_people_parser = face_sub.add_parser("people")
    add_json_flag(face_people_parser)
    face_announcement_parser = face_sub.add_parser("announcement")
    face_announcement_sub = face_announcement_parser.add_subparsers(dest="announcement_command", required=True)
    face_announcement_show_parser = face_announcement_sub.add_parser("show")
    add_json_flag(face_announcement_show_parser)
    face_announcement_set_parser = face_announcement_sub.add_parser("set")
    face_announcement_set_parser.add_argument("--known-text")
    face_announcement_set_parser.add_argument("--unknown-enabled", choices=["0", "1"])
    face_announcement_set_parser.add_argument("--unknown-text")
    add_json_flag(face_announcement_set_parser)
    face_person_announcement_parser = face_sub.add_parser("person-announcement")
    face_person_announcement_sub = face_person_announcement_parser.add_subparsers(dest="person_announcement_command", required=True)
    face_person_announcement_set_parser = face_person_announcement_sub.add_parser("set")
    face_person_announcement_set_parser.add_argument("--person", required=True)
    face_person_announcement_set_parser.add_argument("--text", required=True)
    add_json_flag(face_person_announcement_set_parser)
    face_thumb_parser = face_sub.add_parser("thumb")
    face_thumb_parser.add_argument("--event-id", required=True)
    add_json_flag(face_thumb_parser)
    face_annotate_parser = face_sub.add_parser("annotate")
    face_annotate_parser.add_argument("--event-id", required=True)
    face_annotate_parser.add_argument("--action", choices=sorted(FACE_ANNOTATION_ACTIONS), required=True)
    face_annotate_parser.add_argument("--person", default="")
    face_annotate_parser.add_argument("--greeting", default="")
    add_json_flag(face_annotate_parser)
    face_apply_parser = face_sub.add_parser("apply")
    face_apply_parser.add_argument("--items-json", default="")
    add_json_flag(face_apply_parser)
    face_reload_parser = face_sub.add_parser("reload")
    add_json_flag(face_reload_parser)

    return parser


def dispatch(args):
    if args.command == "status":
        return status_payload()
    if args.command == "diag":
        return diag_payload()
    if args.command == "wifi":
        if args.wifi_command == "show":
            return {"ok": True, "wifi": wifi_show()}
        if args.wifi_command == "set":
            return wifi_set(args)
        if args.wifi_command == "restart":
            return wifi_restart()
    if args.command == "service":
        if args.service_command == "status":
            return service_status(args.module)
        if args.service_command == "restart":
            return service_restart(args.module)
    if args.command == "audio" and args.audio_command == "set":
        return audio_set(args)
    if args.command == "face":
        if args.face_command == "set":
            return face_set(args)
        if args.face_command == "events":
            return face_events(args)
        if args.face_command == "people":
            return face_people(args)
        if args.face_command == "announcement":
            if args.announcement_command == "show":
                return face_announcement_show(args)
            if args.announcement_command == "set":
                return face_announcement_set(args)
        if args.face_command == "person-announcement":
            if args.person_announcement_command == "set":
                return face_person_announcement_set(args)
        if args.face_command == "thumb":
            return face_thumb(args)
        if args.face_command == "annotate":
            return face_annotate(args)
        if args.face_command == "apply":
            return face_apply(args)
        if args.face_command == "reload":
            return face_reload(args)
    return {"ok": False, "error": "unsupported command"}


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        payload = dispatch(args)
    except Exception as exc:  # Keep UART callers on the JSON contract.
        payload = {"ok": False, "error": str(exc), "type": exc.__class__.__name__}
    return emit(payload, json_mode=getattr(args, "json", False))


if __name__ == "__main__":
    sys.exit(main())

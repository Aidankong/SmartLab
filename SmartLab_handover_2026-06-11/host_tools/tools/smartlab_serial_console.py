#!/usr/bin/env python3
"""Windows serial helper for SmartLab RK1126B rescue maintenance."""

import argparse
import getpass
import json
import re
import shlex
import sys
import time


DEFAULT_PORT = "COM7"
DEFAULT_BAUD = 1500000
DEFAULT_COMMAND_TIMEOUT = 45
PROMPT_RE = re.compile(r"(?m)(?:^|\n)[^\n#\$]*[#\$]\s*$")


class SerialConsoleError(RuntimeError):
    pass


class LoginRequiredError(SerialConsoleError):
    pass


class BoardCommandError(SerialConsoleError):
    pass


def extract_json_object(text):
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(text[index:])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    raise BoardCommandError("No JSON object found in board output")


def check_shell_ready(text):
    lowered = text.lower()
    if " login:" in lowered or lowered.strip().endswith("login:"):
        raise LoginRequiredError("Board is at a login prompt. Log in on the serial console first, then rerun this tool.")
    return True


def build_board_command(parts):
    tokens = list(parts)
    if "--json" not in tokens:
        tokens.append("--json")
    return "smartlabctl " + " ".join(shlex.quote(str(token)) for token in tokens)


def import_serial():
    try:
        import serial  # type: ignore
    except ImportError as exc:
        raise SerialConsoleError("pyserial is required: python -m pip install pyserial") from exc
    return serial


def open_serial_connection(serial_module, port, baud, timeout):
    try:
        return serial_module.Serial(port, baud, timeout=timeout)
    except Exception as exc:
        raise SerialConsoleError(f"Could not open serial port {port}: {exc}") from exc


class SerialShell:
    def __init__(self, port=DEFAULT_PORT, baud=DEFAULT_BAUD, timeout=0.2, command_timeout=DEFAULT_COMMAND_TIMEOUT):
        self.port = port
        self.baud = int(baud)
        self.timeout = float(timeout)
        self.command_timeout = float(command_timeout)
        self.serial = None

    def __enter__(self):
        serial = import_serial()
        self.serial = open_serial_connection(serial, self.port, self.baud, self.timeout)
        self.wake()
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.serial is not None:
            self.serial.close()
        self.serial = None

    def write(self, text):
        if self.serial is None:
            raise SerialConsoleError("Serial port is not open")
        self.serial.write(text.encode("utf-8", errors="replace"))

    def read_for(self, seconds):
        if self.serial is None:
            raise SerialConsoleError("Serial port is not open")
        deadline = time.time() + seconds
        chunks = []
        while time.time() < deadline:
            data = self.serial.read(4096)
            if data:
                chunks.append(data.decode("utf-8", errors="replace"))
        return "".join(chunks)

    def wake(self):
        self.write("\r\n")
        output = self.read_for(1.2)
        check_shell_ready(output)
        return output

    def run_json(self, parts):
        command = build_board_command(parts)
        self.write(command + "\r\n")
        deadline = time.time() + self.command_timeout
        buffer = ""
        last_data = time.time()
        while time.time() < deadline:
            chunk = self.read_for(0.25)
            if chunk:
                buffer += chunk
                last_data = time.time()
                check_shell_ready(buffer)
                try:
                    return extract_json_object(buffer)
                except BoardCommandError:
                    pass
            elif time.time() - last_data > 1.0 and PROMPT_RE.search(buffer):
                break
        raise BoardCommandError("Timed out waiting for JSON output from board")


def print_json_summary(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def print_status_summary(payload):
    wifi = payload.get("wifi", {})
    services = payload.get("services", {})
    system = payload.get("system", {})
    print("SmartLab board status")
    print(f"  WiFi: {wifi.get('ssid', '') or wifi.get('configured_ssid', '')} {wifi.get('ip', '')}")
    print(f"  Gateway: {wifi.get('gateway', '')}")
    print(f"  Face running: {services.get('face', {}).get('running')}")
    print(f"  Voice running: {services.get('voice', {}).get('running')}")
    print(f"  Load: {system.get('loadavg', '')}")


def command_status(shell, _args):
    payload = shell.run_json(["status"])
    print_status_summary(payload)
    return payload


def command_diag(shell, _args):
    payload = shell.run_json(["diag"])
    print_json_summary(payload)
    return payload


def command_wifi_show(shell, _args):
    payload = shell.run_json(["wifi", "show"])
    print_json_summary(payload)
    return payload


def command_wifi_restart(shell, _args):
    payload = shell.run_json(["wifi", "restart"])
    print_json_summary(payload)
    return payload


def command_wifi_set(shell, args):
    password = args.password or getpass.getpass("WiFi password: ")
    parts = ["wifi", "set", "--ssid", args.ssid, "--password", password]
    if args.ip:
        parts.extend(["--ip", args.ip])
    if args.gateway:
        parts.extend(["--gateway", args.gateway])
    if args.dns:
        parts.extend(["--dns", args.dns])
    payload = shell.run_json(parts)
    print_json_summary(payload)
    return payload


def command_service(shell, args):
    payload = shell.run_json(["service", args.service_action, args.module])
    print_json_summary(payload)
    return payload


def command_audio_set(shell, args):
    parts = ["audio", "set"]
    if args.sink_volume:
        parts.extend(["--sink-volume", args.sink_volume])
    if args.mic_volume:
        parts.extend(["--mic-volume", args.mic_volume])
    if args.capture is not None:
        parts.extend(["--capture", str(args.capture)])
    payload = shell.run_json(parts)
    print_json_summary(payload)
    return payload


def command_face_set(shell, args):
    parts = ["face", "set"]
    if args.threshold is not None:
        parts.extend(["--threshold", str(args.threshold)])
    if getattr(args, "detector_threshold", None) is not None:
        parts.extend(["--detector-threshold", str(args.detector_threshold)])
    if getattr(args, "min_face_size", None) is not None:
        parts.extend(["--min-face-size", str(args.min_face_size)])
    if getattr(args, "min_blur", None) is not None:
        parts.extend(["--min-blur", str(args.min_blur)])
    if getattr(args, "brightness_min", None) is not None:
        parts.extend(["--brightness-min", str(args.brightness_min)])
    if getattr(args, "brightness_max", None) is not None:
        parts.extend(["--brightness-max", str(args.brightness_max)])
    if args.poll is not None:
        parts.extend(["--poll", str(args.poll)])
    if args.poll_interval is not None:
        parts.extend(["--poll-interval", str(args.poll_interval)])
    if args.ha_webhook:
        parts.extend(["--ha-webhook", args.ha_webhook])
    if args.ha_token:
        parts.extend(["--ha-token", args.ha_token])
    payload = shell.run_json(parts)
    print_json_summary(payload)
    return payload


def menu(shell):
    actions = {
        "1": ("Board status", lambda: shell.run_json(["status"])),
        "2": ("WiFi show", lambda: shell.run_json(["wifi", "show"])),
        "3": ("WiFi restart", lambda: shell.run_json(["wifi", "restart"])),
        "4": ("Service status", lambda: shell.run_json(["service", "status", "all"])),
        "5": ("Restart audio", lambda: shell.run_json(["service", "restart", "audio"])),
        "6": ("Restart face", lambda: shell.run_json(["service", "restart", "face"])),
        "7": ("Diagnostics", lambda: shell.run_json(["diag"])),
    }
    while True:
        print()
        for key, (label, _func) in sorted(actions.items()):
            print(f"{key}. {label}")
        print("q. Quit")
        choice = input("> ").strip().lower()
        if choice in {"q", "quit", "exit"}:
            return
        if choice not in actions:
            print("Unknown choice")
            continue
        _label, func = actions[choice]
        print_json_summary(func())


def command_menu(shell, _args):
    menu(shell)
    return {}


def build_parser():
    parser = argparse.ArgumentParser(description="SmartLab RK1126B serial maintenance console")
    parser.add_argument("--port", default=DEFAULT_PORT)
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD)
    parser.add_argument("--command-timeout", type=float, default=DEFAULT_COMMAND_TIMEOUT)
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("status")
    subparsers.add_parser("diag")
    subparsers.add_parser("wifi-show")
    subparsers.add_parser("wifi-restart")
    subparsers.add_parser("menu")

    wifi_set = subparsers.add_parser("wifi-set")
    wifi_set.add_argument("--ssid", required=True)
    wifi_set.add_argument("--password", default="")
    wifi_set.add_argument("--ip", default="")
    wifi_set.add_argument("--gateway", default="")
    wifi_set.add_argument("--dns", default="")

    service = subparsers.add_parser("service")
    service.add_argument("service_action", choices=["status", "restart"])
    service.add_argument("module", choices=["face", "audio", "voice", "all"])

    audio = subparsers.add_parser("audio-set")
    audio.add_argument("--sink-volume", default="")
    audio.add_argument("--mic-volume", default="")
    audio.add_argument("--capture", type=int)

    face = subparsers.add_parser("face-set")
    face.add_argument("--threshold", type=float)
    face.add_argument("--detector-threshold", type=float)
    face.add_argument("--min-face-size", type=int)
    face.add_argument("--min-blur", type=float)
    face.add_argument("--brightness-min", type=float)
    face.add_argument("--brightness-max", type=float)
    face.add_argument("--poll", type=int, choices=[0, 1])
    face.add_argument("--poll-interval", type=float)
    face.add_argument("--ha-webhook", default="")
    face.add_argument("--ha-token", default="")

    return parser


def dispatch(shell, args):
    handlers = {
        "status": command_status,
        "diag": command_diag,
        "wifi-show": command_wifi_show,
        "wifi-restart": command_wifi_restart,
        "wifi-set": command_wifi_set,
        "service": command_service,
        "audio-set": command_audio_set,
        "face-set": command_face_set,
        "menu": command_menu,
    }
    return handlers[args.command](shell, args)


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        with SerialShell(args.port, args.baud, command_timeout=args.command_timeout) as shell:
            dispatch(shell, args)
    except LoginRequiredError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    except SerialConsoleError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

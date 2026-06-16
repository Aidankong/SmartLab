#!/usr/bin/env python3
"""Deploy helper for the SmartLab ESPHome lab light switch."""

from __future__ import annotations

import argparse
import asyncio
import socket
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO_ROOT / "esphome" / "lab-light-switch.yaml"
DEFAULT_SECRETS = REPO_ROOT / "esphome" / "secrets.yaml"
DEFAULT_DEVICE = "COM5"
DEFAULT_HOST = "192.168.50.60"
DEFAULT_API_PORT = 6053
PLACEHOLDER_VALUES = {"", "CHANGE_ME", "BASE64_32_BYTE_KEY"}
REQUIRED_SECRETS = (
    "wifi_ssid",
    "wifi_password",
    "lab_light_api_key",
    "lab_light_ota_password",
    "lab_light_fallback_ap_password",
)


class SecretStatus:
    def __init__(self, path, missing=(), placeholders=()):
        self.path = Path(path)
        self.missing = tuple(missing)
        self.placeholders = tuple(placeholders)

    @property
    def ready(self):
        return not self.missing and not self.placeholders


def _strip_yaml_scalar(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _read_flat_yaml(path):
    values = {}
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = _strip_yaml_scalar(value)
    return values


def inspect_secrets(path=DEFAULT_SECRETS):
    path = Path(path)
    if not path.exists():
        return SecretStatus(path, missing=REQUIRED_SECRETS)

    values = _read_flat_yaml(path)
    missing = []
    placeholders = []
    for key in REQUIRED_SECRETS:
        if key not in values:
            missing.append(key)
        elif values[key] in PLACEHOLDER_VALUES:
            placeholders.append(key)
    return SecretStatus(path, missing=missing, placeholders=placeholders)


def format_secret_report(status):
    lines = [f"secrets: {status.path}"]
    if status.ready:
        lines.append("status: ready")
        return "\n".join(lines)

    lines.append("status: not ready")
    if status.missing:
        lines.append("missing keys: " + ", ".join(status.missing))
    if status.placeholders:
        lines.append("placeholder keys: " + ", ".join(status.placeholders))
    return "\n".join(lines)


def get_secret_value(path, key):
    values = _read_flat_yaml(path)
    value = values.get(key, "")
    if value in PLACEHOLDER_VALUES:
        return ""
    return value


def _field(source, name, default=""):
    if isinstance(source, dict):
        return source.get(name, default)
    return getattr(source, name, default)


def format_api_report(device_info, entities):
    lines = ["esphome api: connected"]
    for label, key in (
        ("name", "name"),
        ("friendly_name", "friendly_name"),
        ("mac_address", "mac_address"),
        ("esphome_version", "esphome_version"),
        ("compilation_time", "compilation_time"),
    ):
        value = _field(device_info, key)
        if value:
            lines.append(f"{label}: {value}")

    lines.append("entities:")
    for entity in entities:
        entity_type = _field(entity, "type", type(entity).__name__)
        entity_name = _field(entity, "name")
        if entity_name:
            lines.append(f"- {entity_type}: {entity_name}")
    return "\n".join(lines)


def build_esphome_command(action, config_path=DEFAULT_CONFIG, device=None):
    if action not in {"config", "compile", "upload", "logs"}:
        raise ValueError(f"unsupported ESPHome action: {action}")

    command = [sys.executable, "-m", "esphome", action, str(config_path)]
    if device:
        command.extend(["--device", str(device)])
    return command


def run_command(command):
    print("+ " + " ".join(command))
    return subprocess.call(command, cwd=str(REPO_ROOT))


def check_port(host, port, timeout=3):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


async def inspect_api_device(host, port, noise_psk, expected_name=None, timeout=10):
    import aioesphomeapi

    client = aioesphomeapi.APIClient(
        host,
        int(port),
        "",
        client_info="SmartLab ESPHome Inspect",
        noise_psk=noise_psk,
        expected_name=expected_name,
    )
    try:
        await asyncio.wait_for(client.connect(login=True), timeout=timeout)
        info, entities, _services = await asyncio.wait_for(client.device_info_and_list_entities(), timeout=timeout)
        entity_summaries = [
            {
                "type": type(entity).__name__,
                "name": getattr(entity, "name", ""),
            }
            for entity in entities
        ]
        return info, entity_summaries
    finally:
        await client.disconnect()


def command_check(args):
    status = inspect_secrets(args.secrets)
    print(format_secret_report(status))
    return 0 if status.ready else 2


def command_esphome(args, action):
    status = inspect_secrets(args.secrets)
    print(format_secret_report(status))
    if action == "upload" and not status.ready:
        print("upload: refused until required secrets are filled")
        return 2
    if action == "upload":
        compile_result = run_command(build_esphome_command("compile", args.config))
        if compile_result != 0:
            return compile_result
    return run_command(build_esphome_command(action, args.config, device=args.device if action in {"upload", "logs"} else None))


def command_verify_network(args):
    ok = check_port(args.host, args.port, timeout=args.timeout)
    print(f"esphome api: {args.host}:{args.port} {'open' if ok else 'closed'}")
    return 0 if ok else 1


def command_inspect_api(args):
    key = get_secret_value(args.secrets, "lab_light_api_key")
    if not key:
        print("inspect-api: refused because lab_light_api_key is missing or placeholder")
        return 2

    try:
        info, entities = asyncio.run(
            inspect_api_device(
                args.host,
                args.port,
                key,
                expected_name=args.expected_name or None,
                timeout=args.timeout,
            )
        )
    except Exception as exc:
        print(f"inspect-api: failed: {exc.__class__.__name__}: {exc}")
        return 1

    print(format_api_report(info, entities))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=DEFAULT_CONFIG, type=Path)
    parser.add_argument("--secrets", default=DEFAULT_SECRETS, type=Path)
    parser.add_argument("--device", default=DEFAULT_DEVICE)
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("check", help="Check required secrets without printing secret values")
    subparsers.add_parser("config", help="Run ESPHome config validation")
    subparsers.add_parser("compile", help="Compile the ESPHome firmware")
    upload = subparsers.add_parser("upload", help="Upload firmware over serial")
    upload.add_argument("--device", default=argparse.SUPPRESS)
    logs = subparsers.add_parser("logs", help="Tail ESPHome logs")
    logs.add_argument("--device", default=argparse.SUPPRESS)

    verify = subparsers.add_parser("verify-network", help="Check whether the ESPHome API port is reachable")
    verify.add_argument("--host", default=DEFAULT_HOST)
    verify.add_argument("--port", default=DEFAULT_API_PORT, type=int)
    verify.add_argument("--timeout", default=3, type=float)

    inspect_api = subparsers.add_parser("inspect-api", help="Read ESPHome device info without printing API keys")
    inspect_api.add_argument("--host", default=DEFAULT_HOST)
    inspect_api.add_argument("--port", default=DEFAULT_API_PORT, type=int)
    inspect_api.add_argument("--timeout", default=10, type=float)
    inspect_api.add_argument("--expected-name", default="smartlab-lab-light")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "check":
        return command_check(args)
    if args.command == "verify-network":
        return command_verify_network(args)
    if args.command == "inspect-api":
        return command_inspect_api(args)
    return command_esphome(args, args.command)


if __name__ == "__main__":
    raise SystemExit(main())

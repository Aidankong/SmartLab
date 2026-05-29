#!/usr/bin/env python3
"""SmartLab Orange Pi hosted Web console."""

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
    response_headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Content-Length": str(len(body)),
    }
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

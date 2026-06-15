"""HTTP API for RK1126B and local SmartLab clients."""

from __future__ import annotations

import base64
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from .agent import AgentResult, SmartLabAgent
from .asr import AsrUnavailable, build_transcriber
from .config import AgentConfig


class AgentHttpService:
    """Small JSON API around `SmartLabAgent`."""

    def __init__(self, agent: SmartLabAgent, transcriber: Any | None = None):
        self.agent = agent
        self.transcriber = transcriber

    def handle_json(self, method: str, path: str, body: bytes) -> tuple[int, dict]:
        try:
            return self._handle_json(method, path, body)
        except BadRequest as exc:
            return 400, {"success": False, "error": str(exc)}

    def _handle_json(self, method: str, path: str, body: bytes) -> tuple[int, dict]:
        route = urlparse(path).path
        if method == "GET" and route == "/api/health":
            return 200, {
                "ok": True,
                "service": "smartlab-llm-agent",
                "asr_enabled": self.transcriber is not None,
            }

        if method == "POST" and route == "/api/text":
            payload = _parse_json_body(body)
            text = str(payload.get("text", "")).strip()
            if not text:
                return 400, {"success": False, "error": "text is required"}
            result = self.agent.handle_text(text, speak=bool(payload.get("speak", True)))
            return 200 if result.success else 422, _agent_result_payload(result)

        if method == "POST" and route == "/api/audio":
            if not self.transcriber:
                return 503, {"success": False, "error": "ASR is not configured"}
            payload = _parse_json_body(body)
            try:
                audio_bytes = _decode_audio_payload(payload)
            except BadRequest as exc:
                return 400, {"success": False, "error": str(exc)}
            try:
                transcript = self.transcriber.transcribe_wav_bytes(audio_bytes)
            except AsrUnavailable as exc:
                return 503, {"success": False, "error": f"ASR is not available: {exc}"}
            if not transcript:
                return 422, {"success": False, "error": "ASR produced an empty transcript"}
            result = self.agent.handle_text(transcript, speak=bool(payload.get("speak", True)))
            response = _agent_result_payload(result)
            response["transcript"] = transcript
            return 200 if result.success else 422, response

        if method == "POST" and route == "/api/transcribe":
            if not self.transcriber:
                return 503, {"success": False, "error": "ASR is not configured"}
            payload = _parse_json_body(body)
            try:
                audio_bytes = _decode_audio_payload(payload)
            except BadRequest as exc:
                return 400, {"success": False, "error": str(exc)}
            try:
                transcript = self.transcriber.transcribe_wav_bytes(audio_bytes)
            except AsrUnavailable as exc:
                return 503, {"success": False, "error": f"ASR is not available: {exc}"}
            if not transcript:
                return 422, {"success": False, "transcript": "", "error": "ASR produced an empty transcript"}
            return 200, {"success": True, "transcript": transcript}

        if method == "POST" and route == "/api/say":
            payload = _parse_json_body(body)
            text = str(payload.get("text", "")).strip()
            if not text:
                return 400, {"success": False, "error": "text is required"}
            kind = str(payload.get("kind", "wake_ack") or "wake_ack")
            result = self.agent.say_text(text, speak=bool(payload.get("speak", True)), kind=kind)
            return 200 if result.success else 422, _agent_result_payload(result)

        if method == "POST" and route == "/api/welcome":
            payload = _parse_json_body(body)
            name = str(payload.get("name", "")).strip()
            is_known = bool(payload.get("is_known", True))
            result = self.agent.welcome_person(name, is_known=is_known, speak=bool(payload.get("speak", True)))
            return 200 if result.success else 422, _agent_result_payload(result)

        return 404, {"success": False, "error": f"unknown route: {method} {route}"}


def _parse_json_body(body: bytes) -> dict:
    try:
        payload = json.loads(body.decode("utf-8") if body else "{}")
    except json.JSONDecodeError as exc:
        raise BadRequest(f"invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise BadRequest("JSON body must be an object")
    return payload


def _decode_audio_payload(payload: dict) -> bytes:
    audio_base64 = str(payload.get("audio_base64", "")).strip()
    if not audio_base64:
        raise BadRequest("audio_base64 is required")
    try:
        return base64.b64decode(audio_base64, validate=True)
    except (ValueError, TypeError) as exc:
        raise BadRequest(f"invalid audio_base64: {exc}") from exc


def _agent_result_payload(result: AgentResult) -> dict:
    return {
        "success": result.success,
        "spoken_text": result.spoken_text,
        "tool": result.tool,
        "arguments": result.arguments,
        "tool_result": result.tool_result,
    }


class BadRequest(ValueError):
    pass


def make_handler(service: AgentHttpService):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._handle()

        def do_POST(self):
            self._handle()

        def _handle(self):
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
                body = self.rfile.read(length) if length else b""
                status, payload = service.handle_json(self.command, self.path, body)
            except BadRequest as exc:
                status, payload = 400, {"success": False, "error": str(exc)}
            except Exception as exc:
                status, payload = 500, {"success": False, "error": str(exc)}
            self._send_json(status, payload)

        def _send_json(self, status: int, payload: dict):
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            return

    return Handler


def run_agent_server(config: AgentConfig, host: str | None = None, port: int | None = None, enable_asr: bool = True) -> None:
    agent = SmartLabAgent(config)
    transcriber = build_transcriber(config, enabled=enable_asr)
    service = AgentHttpService(agent, transcriber=transcriber)
    server = ThreadingHTTPServer((host or config.http_host, int(port or config.http_port)), make_handler(service))
    print(f"SmartLab LLM Agent HTTP listening on http://{server.server_address[0]}:{server.server_address[1]}")
    print(f"ASR enabled: {transcriber is not None}")
    server.serve_forever()

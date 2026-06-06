"""MQTT publisher for SmartLab speech output."""

from __future__ import annotations

import json
import socket
import time


class MqttTtsPublisher:
    """Publish short TTS messages to the existing SmartLab MQTT topic."""

    def __init__(
        self,
        host: str,
        port: int = 1883,
        topic: str = "smartlab/alerts/tts",
        timeout_seconds: float = 5.0,
    ):
        self.host = host
        self.port = int(port)
        self.topic = topic
        self.timeout_seconds = timeout_seconds

    def publish(self, spoken_text: str, kind: str = "llm_response", name: str = "llm_agent") -> dict:
        payload = {
            "kind": kind,
            "name": name,
            "message": spoken_text,
            "spoken_text": spoken_text,
            "timestamp": time.time(),
        }
        return self.publish_payload(payload)

    def publish_payload(self, payload: dict) -> dict:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        client_id = f"smartlab-llm-agent-{int(time.time() * 1000)}"

        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout_seconds) as sock:
                sock.settimeout(self.timeout_seconds)
                sock.sendall(_connect_packet(client_id))
                packet_type, connack = _read_packet(sock)
                if packet_type != 0x20 or len(connack) < 2 or connack[1] != 0:
                    return {"success": False, "error": f"MQTT CONNACK failed: {connack!r}"}
                sock.sendall(_publish_packet(self.topic, data))
                sock.sendall(b"\xe0\x00")
            return {"success": True}
        except OSError as exc:
            return {"success": False, "error": f"MQTT publish failed: {exc}"}


def _encode_string(value: str) -> bytes:
    data = value.encode("utf-8")
    return len(data).to_bytes(2, "big") + data


def _encode_remaining_length(value: int) -> bytes:
    encoded = bytearray()
    while True:
        byte = value % 128
        value //= 128
        if value:
            byte |= 0x80
        encoded.append(byte)
        if not value:
            return bytes(encoded)


def _packet(packet_type: int, payload: bytes) -> bytes:
    return bytes([packet_type]) + _encode_remaining_length(len(payload)) + payload


def _connect_packet(client_id: str) -> bytes:
    variable = _encode_string("MQTT") + bytes([4, 2]) + (30).to_bytes(2, "big")
    return _packet(0x10, variable + _encode_string(client_id))


def _publish_packet(topic: str, payload: bytes) -> bytes:
    return _packet(0x30, _encode_string(topic) + payload)


def _read_exact(sock: socket.socket, length: int) -> bytes:
    chunks = []
    remaining = length
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("MQTT connection closed")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _read_remaining_length(sock: socket.socket) -> int:
    multiplier = 1
    value = 0
    while True:
        byte = _read_exact(sock, 1)[0]
        value += (byte & 127) * multiplier
        if not byte & 128:
            return value
        multiplier *= 128
        if multiplier > 128 * 128 * 128:
            raise ValueError("Malformed MQTT remaining length")


def _read_packet(sock: socket.socket) -> tuple[int, bytes]:
    packet_type = _read_exact(sock, 1)[0]
    remaining = _read_remaining_length(sock)
    return packet_type, _read_exact(sock, remaining)

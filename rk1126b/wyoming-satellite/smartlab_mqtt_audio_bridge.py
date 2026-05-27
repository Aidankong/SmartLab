#!/usr/bin/env python3
"""Minimal MQTT alert-to-audio bridge for the RK1126B side.

The board image does not need paho-mqtt for this script. It speaks MQTT 3.1.1
QoS 0 directly over a socket and invokes the local audio command for alerts.
"""

import argparse
import json
import logging
import os
import shlex
import socket
import subprocess
import time


LOG = logging.getLogger("smartlab-mqtt-audio")
DEFAULT_TOPIC = "smartlab/alerts/tts"
FALLBACK_MESSAGES = {
    "face_known": "Welcome back",
    "face_unknown": "Unknown visitor detected",
    "test": "Smart Lab alert test",
}


def encode_string(value):
    data = str(value).encode("utf-8")
    if len(data) > 65535:
        raise ValueError("MQTT string too long")
    return len(data).to_bytes(2, "big") + data


def encode_remaining_length(value):
    if value < 0:
        raise ValueError("remaining length must be non-negative")
    encoded = bytearray()
    while True:
        byte = value % 128
        value //= 128
        if value:
            byte |= 0x80
        encoded.append(byte)
        if not value:
            return bytes(encoded)


def decode_remaining_length(data, offset=0):
    multiplier = 1
    value = 0
    while True:
        if offset >= len(data):
            raise ValueError("incomplete remaining length")
        byte = data[offset]
        offset += 1
        value += (byte & 127) * multiplier
        if not byte & 128:
            return value, offset
        multiplier *= 128
        if multiplier > 128 * 128 * 128:
            raise ValueError("malformed remaining length")


def packet(packet_type, payload):
    return bytes([packet_type]) + encode_remaining_length(len(payload)) + payload


def build_connect_packet(client_id, keepalive):
    variable = encode_string("MQTT") + bytes([4, 2]) + int(keepalive).to_bytes(2, "big")
    return packet(0x10, variable + encode_string(client_id))


def build_subscribe_packet(topic, packet_id=1):
    variable = int(packet_id).to_bytes(2, "big")
    return packet(0x82, variable + encode_string(topic) + b"\x00")


def read_exact(sock, length):
    chunks = []
    remaining = length
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("MQTT connection closed")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_remaining_length_from_socket(sock):
    encoded = bytearray()
    while True:
        chunk = read_exact(sock, 1)
        encoded.extend(chunk)
        if not chunk[0] & 128:
            value, _offset = decode_remaining_length(bytes(encoded))
            return value
        if len(encoded) > 4:
            raise ValueError("malformed remaining length")


def read_mqtt_packet(sock):
    first = read_exact(sock, 1)[0]
    remaining = read_remaining_length_from_socket(sock)
    return first, read_exact(sock, remaining)


def connect_mqtt(host, port, client_id, topic, keepalive):
    sock = socket.create_connection((host, int(port)), timeout=10)
    sock.settimeout(float(keepalive))
    sock.sendall(build_connect_packet(client_id, keepalive))
    packet_type, payload = read_mqtt_packet(sock)
    if packet_type != 0x20 or len(payload) < 2 or payload[1] != 0:
        raise ConnectionError(f"MQTT CONNACK failed: type={packet_type:#x} payload={payload!r}")
    sock.sendall(build_subscribe_packet(topic))
    packet_type, payload = read_mqtt_packet(sock)
    if packet_type != 0x90 or not payload or payload[-1] == 0x80:
        raise ConnectionError(f"MQTT SUBACK failed: type={packet_type:#x} payload={payload!r}")
    LOG.info("Subscribed to %s:%s topic=%s", host, port, topic)
    return sock


def parse_publish(packet_type, payload):
    if packet_type & 0xF0 != 0x30:
        return None, None
    if len(payload) < 2:
        return None, None
    topic_len = int.from_bytes(payload[:2], "big")
    cursor = 2 + topic_len
    if cursor > len(payload):
        return None, None
    topic = payload[2:cursor].decode("utf-8", errors="replace")
    qos = (packet_type & 0x06) >> 1
    if qos:
        cursor += 2
    return topic, payload[cursor:]


def is_ascii_text(text):
    return bool(text) and all(32 <= ord(char) <= 126 for char in text)


def alert_message_from_payload(payload):
    fallback = "Smart Lab alert"
    try:
        data = json.loads(payload.decode("utf-8", errors="replace"))
        kind = str(data.get("kind", "") or "")
        fallback = FALLBACK_MESSAGES.get(kind, fallback)
        for key in ("spoken_text", "message", "greeting", "name"):
            text = str(data.get(key, "") or "").strip()
            if is_ascii_text(text):
                return text[:180]
        return fallback
    except (ValueError, TypeError, AttributeError):
        text = payload.decode("utf-8", errors="replace").strip()
        return text[:180] if is_ascii_text(text) else fallback


def build_espeak_command(message, pulse_server="unix:/tmp/pulse-socket", amplitude=180, speed=150):
    return (
        f"PULSE_SERVER={shlex.quote(pulse_server)} "
        f"espeak -a {int(amplitude)} -s {int(speed)} {shlex.quote(message)}"
    )


def play_message(message, dry_run=False):
    command = build_espeak_command(message)
    LOG.info("Playing alert: %s", message)
    if dry_run:
        return 0
    completed = subprocess.run(command, shell=True, timeout=20, check=False)
    return completed.returncode


def run_bridge(args):
    client_id = args.client_id or f"smartlab-rk1126b-{os.getpid()}"
    while True:
        try:
            with connect_mqtt(args.host, args.port, client_id, args.topic, args.keepalive) as sock:
                handled = 0
                while True:
                    try:
                        packet_type, payload = read_mqtt_packet(sock)
                    except socket.timeout:
                        sock.sendall(b"\xc0\x00")
                        continue
                    topic, message_payload = parse_publish(packet_type, payload)
                    if topic != args.topic:
                        continue
                    message = alert_message_from_payload(message_payload)
                    play_message(message, dry_run=args.dry_run)
                    handled += 1
                    if args.once and handled:
                        return 0
        except Exception as exc:
            LOG.warning("MQTT audio bridge reconnecting after error: %s", exc)
            if args.once:
                return 1
            time.sleep(args.reconnect_delay)


def build_parser():
    parser = argparse.ArgumentParser(description="SmartLab MQTT alert audio bridge")
    parser.add_argument("--host", default=os.environ.get("MQTT_HOST", "192.168.10.136"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MQTT_PORT", "1883")))
    parser.add_argument("--topic", default=os.environ.get("MQTT_TOPIC", DEFAULT_TOPIC))
    parser.add_argument("--client-id", default=os.environ.get("MQTT_CLIENT_ID", ""))
    parser.add_argument("--keepalive", type=int, default=int(os.environ.get("MQTT_KEEPALIVE", "30")))
    parser.add_argument("--reconnect-delay", type=float, default=float(os.environ.get("MQTT_RECONNECT_DELAY", "3")))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    return run_bridge(build_parser().parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())

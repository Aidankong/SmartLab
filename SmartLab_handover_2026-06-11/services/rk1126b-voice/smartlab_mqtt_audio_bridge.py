#!/usr/bin/env python3
"""Minimal MQTT alert-to-audio bridge for the RK1126B side.

The board image does not need paho-mqtt for this script. It speaks MQTT 3.1.1
QoS 0 directly over a socket and invokes the local audio command for alerts.
"""

import argparse
import hashlib
import json
import logging
import os
import shlex
import socket
import subprocess
import tempfile
import time
import wave
from pathlib import Path


LOG = logging.getLogger("smartlab-mqtt-audio")
DEFAULT_TOPIC = "smartlab/alerts/tts"
DEFAULT_PIPER_BIN = "/opt/piper/runtime/piper"
DEFAULT_PIPER_MODEL = "/opt/piper/voices/zh_CN-huayan-medium.onnx"
DEFAULT_PIPER_ESPEAK_DATA = "/opt/piper/runtime/espeak-ng-data"
DEFAULT_PULSE_SERVER = "unix:/tmp/pulse-socket"
DEFAULT_PIPER_LEAD_SILENCE_SECONDS = 0.2
DEFAULT_TTS_CACHE_DIR = "/tmp/smartlab-tts-cache"
FALLBACK_MESSAGES = {
    "face_known": "欢迎回来",
    "face_unknown": "注意，检测到陌生人进入实验室",
    "test": "智能实验室语音测试",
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


def is_speakable_text(text):
    return bool(text) and not all(char.isspace() for char in text)


def alert_message_from_payload(payload):
    fallback = "Smart Lab alert"
    try:
        data = parse_alert_payload(payload)
        kind = str(data.get("kind", "") or "")
        fallback = FALLBACK_MESSAGES.get(kind, fallback)
        for key in ("spoken_text", "message", "greeting"):
            text = str(data.get(key, "") or "").strip()
            if is_speakable_text(text):
                return text[:180]
        return fallback
    except (ValueError, TypeError, AttributeError):
        text = payload.decode("utf-8", errors="replace").strip()
        return text[:180] if is_speakable_text(text) else fallback


def parse_alert_payload(payload):
    data = json.loads(payload.decode("utf-8", errors="replace"))
    return data if isinstance(data, dict) else {}


def alert_key_from_payload(payload):
    try:
        data = parse_alert_payload(payload)
    except (ValueError, TypeError, AttributeError):
        return alert_message_from_payload(payload)
    kind = str(data.get("kind", "") or "alert").strip() or "alert"
    name = str(data.get("name", "") or "").strip()
    if name:
        return f"{kind}:{name}"
    return f"{kind}:{alert_message_from_payload(payload)}"


def build_piper_command(
    message,
    output_file,
    piper_bin=DEFAULT_PIPER_BIN,
    model=DEFAULT_PIPER_MODEL,
    espeak_data=DEFAULT_PIPER_ESPEAK_DATA,
):
    command = [
        str(piper_bin),
        "--model",
        str(model),
        "--output_file",
        str(output_file),
    ]
    if espeak_data:
        command.extend(["--espeak_data", str(espeak_data)])
    return command


def build_espeak_command(message, pulse_server=DEFAULT_PULSE_SERVER, amplitude=180, speed=150):
    return (
        f"PULSE_SERVER={shlex.quote(pulse_server)} "
        f"espeak -a {int(amplitude)} -s {int(speed)} {shlex.quote(message)}"
    )


def piper_available(piper_bin, model):
    return Path(piper_bin).exists() and Path(model).exists()


def add_leading_silence(source_file, output_file, seconds):
    seconds = max(0.0, float(seconds or 0.0))
    with wave.open(str(source_file), "rb") as source:
        params = source.getparams()
        frames = source.readframes(source.getnframes())

    with wave.open(str(output_file), "wb") as output:
        output.setparams(params)
        if seconds > 0:
            frame_count = int(params.framerate * seconds)
            output.writeframes(b"\x00" * frame_count * params.nchannels * params.sampwidth)
        output.writeframes(frames)


def piper_cache_path(message, args):
    if getattr(args, "no_tts_cache", False):
        return None
    cache_dir = str(getattr(args, "tts_cache_dir", "") or "").strip()
    if not cache_dir:
        return None
    key_payload = {
        "engine": "piper",
        "message": str(message),
        "model": str(getattr(args, "piper_model", "")),
        "espeak_data": str(getattr(args, "piper_espeak_data", "")),
    }
    key = hashlib.sha256(
        json.dumps(key_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return Path(cache_dir) / f"{key}.wav"


def play_with_piper(message, args):
    padded_file = None
    temp_files = []
    cache_path = piper_cache_path(message, args)
    if cache_path and cache_path.exists() and cache_path.stat().st_size > 44:
        output_file = str(cache_path)
    else:
        with tempfile.NamedTemporaryFile(prefix="smartlab-piper-", suffix=".wav", delete=False) as wav:
            output_file = wav.name
        temp_files.append(output_file)
        command = build_piper_command(message, output_file, args.piper_bin, args.piper_model, args.piper_espeak_data)
        env = os.environ.copy()
        env["LD_LIBRARY_PATH"] = str(Path(args.piper_bin).resolve().parent)
        subprocess.run(
            command,
            input=(message + "\n").encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=args.piper_timeout,
            check=True,
            env=env,
        )
        if cache_path:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            temp_cache = cache_path.with_name(f".{cache_path.name}.{os.getpid()}.tmp")
            temp_cache.write_bytes(Path(output_file).read_bytes())
            os.replace(temp_cache, cache_path)
            output_file = str(cache_path)
    try:
        play_env = os.environ.copy()
        play_env["PULSE_SERVER"] = args.pulse_server
        play_file = output_file
        if args.piper_lead_silence_seconds > 0:
            with tempfile.NamedTemporaryFile(prefix="smartlab-piper-padded-", suffix=".wav", delete=False) as wav:
                padded_file = wav.name
            temp_files.append(padded_file)
            add_leading_silence(output_file, padded_file, args.piper_lead_silence_seconds)
            play_file = padded_file
        subprocess.run(["paplay", play_file], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20, check=True, env=play_env)
        return 0
    finally:
        for path in temp_files:
            try:
                os.unlink(path)
            except OSError:
                pass


def play_message(message, args, dry_run=False):
    LOG.info("Playing alert: %s", message)
    if dry_run:
        return 0
    if args.tts_engine == "piper" and piper_available(args.piper_bin, args.piper_model):
        try:
            return play_with_piper(message, args)
        except Exception as exc:
            LOG.warning("Piper playback failed, falling back to espeak: %s", exc)
    command = build_espeak_command(message, args.pulse_server)
    completed = subprocess.run(command, shell=True, timeout=20, check=False)
    return completed.returncode


def run_bridge(args):
    client_id = args.client_id or f"smartlab-rk1126b-{os.getpid()}"
    last_played = {}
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
                    alert_key = alert_key_from_payload(message_payload)
                    now = time.monotonic()
                    if args.cooldown_seconds > 0 and now - last_played.get(alert_key, 0) < args.cooldown_seconds:
                        LOG.info("Skipping alert during cooldown: %s", alert_key)
                        continue
                    last_played[alert_key] = now
                    play_message(message, args, dry_run=args.dry_run)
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
    parser.add_argument("--host", default=os.environ.get("MQTT_HOST", "192.168.50.55"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MQTT_PORT", "1883")))
    parser.add_argument("--topic", default=os.environ.get("MQTT_TOPIC", DEFAULT_TOPIC))
    parser.add_argument("--client-id", default=os.environ.get("MQTT_CLIENT_ID", ""))
    parser.add_argument("--keepalive", type=int, default=int(os.environ.get("MQTT_KEEPALIVE", "30")))
    parser.add_argument("--reconnect-delay", type=float, default=float(os.environ.get("MQTT_RECONNECT_DELAY", "3")))
    parser.add_argument("--tts-engine", choices=["piper", "espeak"], default=os.environ.get("TTS_ENGINE", "piper"))
    parser.add_argument("--piper-bin", default=os.environ.get("PIPER_BIN", DEFAULT_PIPER_BIN))
    parser.add_argument("--piper-model", default=os.environ.get("PIPER_MODEL", DEFAULT_PIPER_MODEL))
    parser.add_argument("--piper-espeak-data", default=os.environ.get("PIPER_ESPEAK_DATA", DEFAULT_PIPER_ESPEAK_DATA))
    parser.add_argument("--piper-timeout", type=float, default=float(os.environ.get("PIPER_TIMEOUT", "30")))
    parser.add_argument(
        "--piper-lead-silence-seconds",
        type=float,
        default=float(os.environ.get("PIPER_LEAD_SILENCE_SECONDS", str(DEFAULT_PIPER_LEAD_SILENCE_SECONDS))),
    )
    parser.add_argument("--tts-cache-dir", default=os.environ.get("TTS_CACHE_DIR", DEFAULT_TTS_CACHE_DIR))
    parser.add_argument("--no-tts-cache", action="store_true", default=os.environ.get("NO_TTS_CACHE", "") == "1")
    parser.add_argument("--pulse-server", default=os.environ.get("PULSE_SERVER", DEFAULT_PULSE_SERVER))
    parser.add_argument("--cooldown-seconds", type=float, default=float(os.environ.get("ALERT_COOLDOWN_SECONDS", "0")))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    return run_bridge(build_parser().parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Record one RK1126B command utterance and send it to Friday's LLM Agent."""

from __future__ import annotations

import argparse
from array import array
import base64
from collections import deque
import errno
import io
import json
import math
import os
import subprocess
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlparse, urlunparse
import urllib.request
import wave


DEFAULT_AGENT_URL = "http://192.168.50.66:8765/api/audio"
DEFAULT_DEVICE = "hw:0,0"
DEFAULT_RATE = 48000
DEFAULT_CHANNELS = 2
DEFAULT_BEEP_FREQUENCY = 880.0
DEFAULT_BEEP_TONE_SECONDS = 0.18
DEFAULT_BEEP_GAP_SECONDS = 0.16
DEFAULT_BEEP_RATE = 48000
DEFAULT_BEEP_AMPLITUDE = 12000
DEFAULT_WAKE_WORDS = "hey jarvis,jarvis"
DEFAULT_WAKE_REPLY = "你好主人"
DEFAULT_OPENWAKEWORD_MODEL = "/opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx"


class ProcessLockBusy(RuntimeError):
    """Raised when another voice capture process already holds the mic lock."""


class OpenWakeWordUnavailable(RuntimeError):
    """Raised when local OpenWakeWord inference cannot be initialized."""


def acquire_process_lock(lock_path: str, opener=open, locker=None):
    if not lock_path:
        return None

    directory = os.path.dirname(lock_path)
    if directory:
        os.makedirs(directory, exist_ok=True)

    handle = opener(lock_path, "w")
    if locker is None:
        try:
            import fcntl
        except ImportError:
            handle.close()
            return None

        def locker(file_handle):
            fcntl.flock(file_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    try:
        locker(handle)
    except BlockingIOError as exc:
        handle.close()
        raise ProcessLockBusy(f"Another SmartLab voice capture process is already running: {lock_path}") from exc
    except OSError as exc:
        handle.close()
        if exc.errno in (errno.EACCES, errno.EAGAIN):
            raise ProcessLockBusy(f"Another SmartLab voice capture process is already running: {lock_path}") from exc
        raise

    try:
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
    except Exception:
        pass
    return handle


def release_process_lock(handle, unlocker=None) -> None:
    if handle is None:
        return
    if unlocker is None:
        try:
            import fcntl
        except ImportError:
            unlocker = None
        else:
            unlocker = lambda file_handle: fcntl.flock(file_handle.fileno(), fcntl.LOCK_UN)

    try:
        if unlocker is not None:
            unlocker(handle)
    except Exception:
        pass
    try:
        handle.close()
    except Exception:
        pass


def build_arecord_command(
    output_path: str,
    duration: int = 5,
    device: str = DEFAULT_DEVICE,
    rate: int = DEFAULT_RATE,
    channels: int = DEFAULT_CHANNELS,
) -> list[str]:
    return [
        "arecord",
        "-q",
        "-D",
        str(device),
        "-f",
        "S16_LE",
        "-r",
        str(rate),
        "-c",
        str(channels),
        "-d",
        str(duration),
        output_path,
    ]


def record_wav(duration: int, device: str, rate: int, channels: int) -> bytes:
    with tempfile.NamedTemporaryFile(prefix="smartlab-command-", suffix=".wav", delete=False) as wav:
        path = wav.name
    try:
        command = build_arecord_command(path, duration=duration, device=device, rate=rate, channels=channels)
        subprocess.run(command, timeout=duration + 5, check=True)
        with open(path, "rb") as handle:
            return handle.read()
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def build_raw_arecord_command(device: str, rate: int, channels: int) -> list[str]:
    return [
        "arecord",
        "-q",
        "-D",
        str(device),
        "-f",
        "S16_LE",
        "-r",
        str(rate),
        "-c",
        str(channels),
        "-t",
        "raw",
    ]


def iter_arecord_pcm_chunks(
    max_seconds: float,
    device: str,
    rate: int,
    channels: int,
    frame_ms: int,
    popen=subprocess.Popen,
):
    bytes_per_chunk = max(2, int(rate * channels * 2 * frame_ms / 1000))
    max_chunks = max(1, int(math.ceil(max_seconds * 1000 / frame_ms)))
    process = popen(
        build_raw_arecord_command(device, rate, channels),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(max_chunks):
            chunk = process.stdout.read(bytes_per_chunk) if process.stdout else b""
            if not chunk:
                break
            yield chunk
    finally:
        stop_process(process)


def stop_process(process, timeout: float = 1) -> None:
    try:
        process.terminate()
    except OSError:
        pass
    try:
        process.wait(timeout=timeout)
        return
    except Exception:
        pass
    try:
        process.kill()
    except OSError:
        pass
    try:
        process.wait(timeout=timeout)
    except Exception:
        pass


def pcm_rms(pcm_bytes: bytes) -> int:
    if len(pcm_bytes) < 2:
        return 0
    total = 0
    count = 0
    for index in range(0, len(pcm_bytes) - 1, 2):
        sample = int.from_bytes(pcm_bytes[index : index + 2], "little", signed=True)
        total += sample * sample
        count += 1
    return int(math.sqrt(total / count)) if count else 0


def wav_rms(audio_bytes: bytes) -> int:
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wav:
            pcm_bytes = wav.readframes(wav.getnframes())
    except (EOFError, wave.Error):
        return 0
    return pcm_rms(pcm_bytes)


def collect_vad_pcm(
    chunks,
    frame_ms: int = 100,
    speech_threshold: int = 500,
    silence_seconds: float = 0.8,
    pre_roll_seconds: float = 0.3,
) -> bytes:
    silence_chunks = max(1, int(math.ceil(silence_seconds * 1000 / frame_ms)))
    pre_roll_chunks = max(0, int(math.ceil(pre_roll_seconds * 1000 / frame_ms)))
    pre_roll = deque(maxlen=pre_roll_chunks)
    recording = False
    silence_count = 0
    captured: list[bytes] = []

    for chunk in chunks:
        is_speech = pcm_rms(chunk) >= speech_threshold
        if not recording:
            if is_speech:
                recording = True
                captured.extend(pre_roll)
                captured.append(chunk)
                silence_count = 0
            elif pre_roll_chunks:
                pre_roll.append(chunk)
            continue

        captured.append(chunk)
        if is_speech:
            silence_count = 0
            continue
        silence_count += 1
        if silence_count >= silence_chunks:
            break

    return b"".join(captured)


def build_wav_from_pcm(pcm_bytes: bytes, rate: int, channels: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(int(channels))
        wav.setsampwidth(2)
        wav.setframerate(int(rate))
        wav.writeframes(pcm_bytes)
    return buffer.getvalue()


def pcm16le_to_mono16k_samples(
    pcm_bytes: bytes,
    input_rate: int,
    input_channels: int,
    output_rate: int = 16000,
) -> array:
    if input_channels <= 0 or input_rate <= 0 or output_rate <= 0:
        return array("h")

    samples = array("h")
    usable_bytes = len(pcm_bytes) - (len(pcm_bytes) % 2)
    samples.frombytes(pcm_bytes[:usable_bytes])

    frame_count = len(samples) // input_channels
    if frame_count <= 0:
        return array("h")

    output = array("h")
    ratio = input_rate / output_rate
    output_frames = int(frame_count / ratio)
    for output_index in range(output_frames):
        frame_index = int(output_index * ratio)
        base = frame_index * input_channels
        mixed = sum(samples[base : base + input_channels]) / input_channels
        output.append(int(mixed))
    return output


def sibling_model_path(model_path: str, filename: str) -> str:
    if "/" in model_path and "\\" not in model_path:
        return f"{model_path.rsplit('/', 1)[0]}/{filename}"
    return os.path.join(os.path.dirname(model_path), filename)


class OpenWakeWordDetector:
    def __init__(
        self,
        model_path: str,
        threshold: float = 0.5,
        model_factory=None,
        path_exists=os.path.exists,
    ):
        if not model_path:
            raise OpenWakeWordUnavailable("OpenWakeWord model path is required")
        if not path_exists(model_path):
            raise OpenWakeWordUnavailable(f"OpenWakeWord model not found: {model_path}")
        if model_factory is None:
            try:
                from openwakeword.model import Model
            except Exception as exc:
                raise OpenWakeWordUnavailable(f"openwakeword is not available: {exc}") from exc
            model_factory = Model

        self.model_path = model_path
        self.threshold = float(threshold)
        model_kwargs = {}
        melspec_model_path = sibling_model_path(model_path, "melspectrogram.onnx")
        embedding_model_path = sibling_model_path(model_path, "embedding_model.onnx")
        if path_exists(melspec_model_path):
            model_kwargs["melspec_model_path"] = melspec_model_path
        if path_exists(embedding_model_path):
            model_kwargs["embedding_model_path"] = embedding_model_path
        self.model = model_factory(wakeword_models=[model_path], inference_framework="onnx", **model_kwargs)

    def predict(self, samples) -> dict:
        try:
            import numpy as np
        except Exception as exc:
            raise OpenWakeWordUnavailable(f"numpy is not available: {exc}") from exc

        audio = np.asarray(samples, dtype=np.int16)
        scores = self.model.predict(audio)
        if not scores:
            return {"detected": False, "label": "", "score": 0.0, "scores": {}}

        label, score = max(scores.items(), key=lambda item: float(item[1]))
        score = float(score)
        return {
            "detected": score >= self.threshold,
            "label": str(label),
            "score": score,
            "scores": {str(key): float(value) for key, value in scores.items()},
        }


def detect_openwakeword_in_chunks(
    args,
    detector_factory=OpenWakeWordDetector,
    chunk_iter=iter_arecord_pcm_chunks,
    detector=None,
) -> dict:
    if detector is None:
        detector = detector_factory(args.openwakeword_model, args.openwakeword_threshold)
    best = {"detected": False, "label": "", "score": 0.0, "scores": {}}
    chunks = chunk_iter(
        args.wake_chunk_seconds,
        args.device,
        args.rate,
        args.channels,
        args.openwakeword_frame_ms,
    )
    for pcm_chunk in chunks:
        samples = pcm16le_to_mono16k_samples(pcm_chunk, args.rate, args.channels)
        if not samples:
            continue
        result = detector.predict(samples)
        if result.get("score", 0.0) > best.get("score", 0.0):
            best = result
        if result.get("detected"):
            return result
    return best


def record_vad_wav(args) -> bytes:
    chunks = iter_arecord_pcm_chunks(
        args.vad_max_seconds,
        args.device,
        args.rate,
        args.channels,
        args.vad_frame_ms,
    )
    pcm = collect_vad_pcm(
        chunks,
        frame_ms=args.vad_frame_ms,
        speech_threshold=args.vad_threshold,
        silence_seconds=args.vad_silence_seconds,
        pre_roll_seconds=args.vad_pre_roll_seconds,
    )
    return build_wav_from_pcm(pcm, args.rate, args.channels)


def build_beep_wav_bytes(
    count: int = 3,
    rate: int = DEFAULT_BEEP_RATE,
    frequency: float = DEFAULT_BEEP_FREQUENCY,
    tone_seconds: float = DEFAULT_BEEP_TONE_SECONDS,
    gap_seconds: float = DEFAULT_BEEP_GAP_SECONDS,
    amplitude: int = DEFAULT_BEEP_AMPLITUDE,
) -> bytes:
    samples: list[int] = []
    tone_frames = max(0, int(rate * tone_seconds))
    gap_frames = max(0, int(rate * gap_seconds))
    for _ in range(max(0, int(count))):
        for frame in range(tone_frames):
            value = int(amplitude * math.sin(2 * math.pi * frequency * frame / rate))
            samples.append(value)
        samples.extend([0] * gap_frames)

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"".join(sample.to_bytes(2, "little", signed=True) for sample in samples))
    return buffer.getvalue()


def play_ready_beeps(count: int = 3, device: str = DEFAULT_DEVICE, runner=subprocess.run) -> None:
    if count <= 0:
        return
    runner(
        ["aplay", "-q", "-D", str(device), "-"],
        input=build_beep_wav_bytes(count=count),
        check=True,
    )


def build_audio_payload(audio_bytes: bytes, speak: bool = True) -> bytes:
    payload = {
        "format": "wav",
        "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
        "speak": bool(speak),
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def post_json(api_url: str, payload: dict, timeout: float = 60.0, urlopen=urllib.request.urlopen) -> dict:
    request = urllib.request.Request(
        api_url,
        data=json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        response = urlopen(request, timeout=timeout)
    except HTTPError as exc:
        body = exc.read()
        if body:
            result = parse_agent_response(body)
            result["status"] = exc.code
            return result
        return {"success": False, "error": str(exc), "status": exc.code, "raw": {}}
    with response:
        return parse_agent_response(response.read())


def post_audio(
    agent_url: str,
    audio_bytes: bytes,
    speak: bool = True,
    timeout: float = 60.0,
    urlopen=urllib.request.urlopen,
) -> dict:
    payload = {
        "format": "wav",
        "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
        "speak": bool(speak),
    }
    return post_json(agent_url, payload, timeout=timeout, urlopen=urlopen)


def post_transcribe(transcribe_url: str, audio_bytes: bytes, timeout: float = 60.0) -> dict:
    payload = {
        "format": "wav",
        "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
    }
    return post_json(transcribe_url, payload, timeout=timeout)


def post_say(say_url: str, text: str, kind: str = "wake_ack", speak: bool = True, timeout: float = 30.0) -> dict:
    return post_json(
        say_url,
        {"text": text, "kind": kind, "speak": bool(speak)},
        timeout=timeout,
    )


def parse_agent_response(body: bytes) -> dict:
    data = json.loads(body.decode("utf-8"))
    return {
        "success": bool(data.get("success")),
        "transcript": data.get("transcript", ""),
        "spoken_text": data.get("spoken_text", ""),
        "tool": data.get("tool", ""),
        "error": data.get("error", ""),
        "raw": data,
    }


def derive_api_url(agent_url: str, api_path: str) -> str:
    path = api_path if str(api_path).startswith("/") else f"/{api_path}"
    parsed = urlparse(agent_url)
    return urlunparse(parsed._replace(path=path, params="", query="", fragment=""))


def parse_wake_words(value: str) -> list[str]:
    return [word.strip() for word in str(value or "").split(",") if word.strip()]


def contains_wake_word(transcript: str, wake_words: list[str]) -> bool:
    normalized = str(transcript or "").lower()
    return any(word.lower() in normalized for word in wake_words)


def describe_wake_target(args, wake_words: list[str]) -> str:
    if getattr(args, "wake_mode", "") == "openwakeword":
        model_name = os.path.splitext(os.path.basename(str(getattr(args, "openwakeword_model", ""))))[0]
        if model_name.endswith("_v0.1"):
            model_name = model_name[: -len("_v0.1")]
        return model_name.replace("_", " ") or "OpenWakeWord"
    return ", ".join(wake_words) or "wake word"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Record and send one Friday voice command")
    parser.add_argument("--agent-url", default=os.environ.get("SMARTLAB_AGENT_URL", DEFAULT_AGENT_URL))
    parser.add_argument("--transcribe-url", default=os.environ.get("SMARTLAB_TRANSCRIBE_URL", ""))
    parser.add_argument("--say-url", default=os.environ.get("SMARTLAB_SAY_URL", ""))
    parser.add_argument("--duration", type=int, default=int(os.environ.get("SMARTLAB_COMMAND_SECONDS", "5")))
    parser.add_argument("--device", default=os.environ.get("SMARTLAB_AUDIO_DEVICE", DEFAULT_DEVICE))
    parser.add_argument("--rate", type=int, default=int(os.environ.get("SMARTLAB_AUDIO_RATE", str(DEFAULT_RATE))))
    parser.add_argument("--channels", type=int, default=int(os.environ.get("SMARTLAB_AUDIO_CHANNELS", str(DEFAULT_CHANNELS))))
    parser.add_argument("--ready-beeps", type=int, default=int(os.environ.get("SMARTLAB_READY_BEEPS", "0")))
    parser.add_argument("--beep-device", default=os.environ.get("SMARTLAB_BEEP_DEVICE", DEFAULT_DEVICE))
    parser.add_argument(
        "--pre-record-delay",
        type=float,
        default=float(os.environ.get("SMARTLAB_PRE_RECORD_DELAY", "0.5")),
    )
    parser.add_argument("--wake-loop", action="store_true")
    parser.add_argument(
        "--wake-mode",
        choices=["asr", "openwakeword"],
        default=os.environ.get("SMARTLAB_WAKE_MODE", "asr"),
    )
    parser.add_argument("--wake-chunk-seconds", type=int, default=int(os.environ.get("SMARTLAB_WAKE_CHUNK_SECONDS", "2")))
    parser.add_argument("--wake-words", default=os.environ.get("SMARTLAB_WAKE_WORDS", DEFAULT_WAKE_WORDS))
    parser.add_argument("--wake-reply", default=os.environ.get("SMARTLAB_WAKE_REPLY", DEFAULT_WAKE_REPLY))
    parser.add_argument("--after-wake-delay", type=float, default=float(os.environ.get("SMARTLAB_AFTER_WAKE_DELAY", "0.5")))
    parser.add_argument("--wake-poll-delay", type=float, default=float(os.environ.get("SMARTLAB_WAKE_POLL_DELAY", "0.2")))
    parser.add_argument(
        "--post-command-cooldown",
        type=float,
        default=float(os.environ.get("SMARTLAB_POST_COMMAND_COOLDOWN", "8.0")),
    )
    parser.add_argument("--wake-max-checks", type=int, default=int(os.environ.get("SMARTLAB_WAKE_MAX_CHECKS", "0")))
    parser.add_argument("--wake-vad-threshold", type=int, default=int(os.environ.get("SMARTLAB_WAKE_VAD_THRESHOLD", "0")))
    parser.add_argument(
        "--openwakeword-model",
        default=os.environ.get("SMARTLAB_OPENWAKEWORD_MODEL", DEFAULT_OPENWAKEWORD_MODEL),
    )
    parser.add_argument(
        "--openwakeword-threshold",
        type=float,
        default=float(os.environ.get("SMARTLAB_OPENWAKEWORD_THRESHOLD", "0.5")),
    )
    parser.add_argument(
        "--openwakeword-frame-ms",
        type=int,
        default=int(os.environ.get("SMARTLAB_OPENWAKEWORD_FRAME_MS", "80")),
    )
    parser.add_argument("--vad-command", action="store_true")
    parser.add_argument("--vad-max-seconds", type=float, default=float(os.environ.get("SMARTLAB_VAD_MAX_SECONDS", "6.0")))
    parser.add_argument("--vad-silence-seconds", type=float, default=float(os.environ.get("SMARTLAB_VAD_SILENCE_SECONDS", "0.8")))
    parser.add_argument("--vad-threshold", type=int, default=int(os.environ.get("SMARTLAB_VAD_THRESHOLD", "500")))
    parser.add_argument("--vad-frame-ms", type=int, default=int(os.environ.get("SMARTLAB_VAD_FRAME_MS", "100")))
    parser.add_argument(
        "--vad-pre-roll-seconds",
        type=float,
        default=float(os.environ.get("SMARTLAB_VAD_PRE_ROLL_SECONDS", "0.3")),
    )
    parser.add_argument(
        "--capture-lock-file",
        default=os.environ.get("SMARTLAB_CAPTURE_LOCK_FILE", "/tmp/smartlab-voice-capture.lock"),
    )
    parser.add_argument("--no-speak", action="store_true")
    return parser


def run_once(
    args,
    recorder=record_wav,
    poster=post_audio,
    beeper=play_ready_beeps,
    sleeper=time.sleep,
    printer=print,
) -> int:
    if args.ready_beeps > 0:
        printer(f"Playing {args.ready_beeps} ready beeps on {args.beep_device}...")
        beeper(args.ready_beeps, args.beep_device)
        if args.pre_record_delay > 0:
            sleeper(args.pre_record_delay)
    printer(f"Recording {args.duration}s from {args.device}...")
    audio = recorder(args.duration, args.device, args.rate, args.channels)
    printer(f"Sending {len(audio)} bytes to {args.agent_url}...")
    result = poster(args.agent_url, audio, speak=not args.no_speak)
    printer(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["success"] else 1


def run_wake_loop(
    args,
    recorder=record_wav,
    transcriber=post_transcribe,
    sayer=post_say,
    poster=post_audio,
    vad_recorder=record_vad_wav,
    local_wake_detector=detect_openwakeword_in_chunks,
    openwakeword_detector_factory=OpenWakeWordDetector,
    sleeper=time.sleep,
    printer=print,
) -> int:
    wake_words = parse_wake_words(args.wake_words)
    wake_target = describe_wake_target(args, wake_words)
    transcribe_url = args.transcribe_url or derive_api_url(args.agent_url, "/api/transcribe")
    say_url = args.say_url or derive_api_url(args.agent_url, "/api/say")
    local_detector = None
    if args.wake_mode == "openwakeword":
        local_detector = openwakeword_detector_factory(args.openwakeword_model, args.openwakeword_threshold)
    checks = 0
    while True:
        if args.wake_max_checks and checks >= args.wake_max_checks:
            return 0
        checks += 1
        printer(f"Listening for {wake_target} ({args.wake_chunk_seconds}s)...")
        if args.wake_mode == "openwakeword":
            wake_result = local_wake_detector(args, detector=local_detector)
            if not wake_result.get("detected"):
                if args.wake_poll_delay > 0:
                    sleeper(args.wake_poll_delay)
                continue
            transcript = f"{wake_result.get('label', 'hey_jarvis')} ({float(wake_result.get('score', 0.0)):.2f})"
        else:
            try:
                wake_audio = recorder(args.wake_chunk_seconds, args.device, args.rate, args.channels)
            except subprocess.CalledProcessError as exc:
                printer(f"Wake capture failed ({exc}); retrying...")
                if args.wake_poll_delay > 0:
                    sleeper(args.wake_poll_delay)
                continue
            if args.wake_vad_threshold > 0 and wav_rms(wake_audio) < args.wake_vad_threshold:
                printer("Wake chunk below local VAD threshold; skipping ASR.")
                if args.wake_poll_delay > 0:
                    sleeper(args.wake_poll_delay)
                continue
            wake_result = transcriber(transcribe_url, wake_audio)
            transcript = str(wake_result.get("transcript", "")).strip()
            if not contains_wake_word(transcript, wake_words):
                if args.wake_poll_delay > 0:
                    sleeper(args.wake_poll_delay)
                continue

        printer(f"Wake word detected: {transcript}")
        sayer(say_url, args.wake_reply, kind="wake_ack", speak=True)
        if args.after_wake_delay > 0:
            sleeper(args.after_wake_delay)
        if args.vad_command:
            printer(f"Recording command with local VAD on {args.device}...")
            command_audio = vad_recorder(args)
        else:
            printer(f"Recording command {args.duration}s from {args.device}...")
            command_audio = recorder(args.duration, args.device, args.rate, args.channels)
        printer(f"Sending {len(command_audio)} bytes to {args.agent_url}...")
        result = poster(args.agent_url, command_audio, speak=not args.no_speak)
        printer(json.dumps(result, ensure_ascii=False, indent=2))
        if args.post_command_cooldown > 0:
            printer(f"Cooling down for {args.post_command_cooldown}s after command...")
            sleeper(args.post_command_cooldown)
        if args.wake_max_checks:
            return 0 if result["success"] else 1
        if args.wake_poll_delay > 0:
            sleeper(args.wake_poll_delay)


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        lock_handle = acquire_process_lock(args.capture_lock_file)
    except ProcessLockBusy as exc:
        print(str(exc))
        return 2
    try:
        if args.wake_loop:
            return run_wake_loop(args)
        return run_once(args)
    finally:
        release_process_lock(lock_handle)


if __name__ == "__main__":
    raise SystemExit(main())

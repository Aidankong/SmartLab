import base64
from array import array
import io
import importlib.util
import json
import subprocess
import unittest
import wave
from pathlib import Path
from urllib.error import HTTPError


MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "rk1126b"
    / "wyoming-satellite"
    / "smartlab_voice_command_client.py"
)


def load_module():
    spec = importlib.util.spec_from_file_location("smartlab_voice_command_client", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SmartLabVoiceCommandClientTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_build_audio_payload_encodes_wav_bytes(self):
        payload = self.mod.build_audio_payload(b"RIFFwav", speak=False)

        data = json.loads(payload.decode("utf-8"))

        self.assertEqual(base64.b64decode(data["audio_base64"]), b"RIFFwav")
        self.assertFalse(data["speak"])
        self.assertEqual(data["format"], "wav")

    def test_build_arecord_command_uses_es8390_defaults(self):
        command = self.mod.build_arecord_command("/tmp/cmd.wav", duration=4)

        self.assertEqual(command[0], "arecord")
        self.assertIn("-D", command)
        self.assertIn("hw:0,0", command)
        self.assertIn("-r", command)
        self.assertIn("48000", command)
        self.assertEqual(command[-1], "/tmp/cmd.wav")

    def test_parser_description_names_friday(self):
        parser = self.mod.build_parser()

        self.assertIn("Friday", parser.description)

    def test_openwakeword_defaults_to_official_hey_jarvis_model(self):
        args = self.mod.build_parser().parse_args([])

        self.assertEqual(
            args.openwakeword_model,
            "/opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx",
        )
        self.assertEqual(self.mod.parse_wake_words(self.mod.DEFAULT_WAKE_WORDS), ["hey jarvis", "jarvis"])

    def test_beep_wav_bytes_are_valid_mono_pcm(self):
        wav_bytes = self.mod.build_beep_wav_bytes(count=3, rate=16000, tone_seconds=0.01, gap_seconds=0.01)

        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            self.assertEqual(wav.getnchannels(), 1)
            self.assertEqual(wav.getsampwidth(), 2)
            self.assertEqual(wav.getframerate(), 16000)
            self.assertEqual(wav.getnframes(), 960)

    def test_pcm_rms_detects_speech_energy(self):
        silence = (0).to_bytes(2, "little", signed=True) * 160
        speech = (2000).to_bytes(2, "little", signed=True) * 160

        self.assertEqual(self.mod.pcm_rms(silence), 0)
        self.assertEqual(self.mod.pcm_rms(speech), 2000)

    def test_collect_vad_pcm_keeps_preroll_and_stops_after_silence(self):
        quiet = (0).to_bytes(2, "little", signed=True) * 160
        speech = (2000).to_bytes(2, "little", signed=True) * 160
        chunks = [quiet, quiet, speech, speech, quiet, quiet, quiet, speech]

        pcm = self.mod.collect_vad_pcm(
            chunks,
            frame_ms=10,
            speech_threshold=500,
            silence_seconds=0.02,
            pre_roll_seconds=0.01,
        )

        self.assertEqual(pcm, quiet + speech + speech + quiet + quiet)

    def test_build_wav_from_pcm_wraps_raw_audio(self):
        pcm = (1200).to_bytes(2, "little", signed=True) * 160

        wav_bytes = self.mod.build_wav_from_pcm(pcm, rate=16000, channels=1)

        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            self.assertEqual(wav.getnchannels(), 1)
            self.assertEqual(wav.getsampwidth(), 2)
            self.assertEqual(wav.getframerate(), 16000)
            self.assertEqual(wav.readframes(160), pcm)

    def test_pcm16le_to_mono16k_downsamples_48k_stereo(self):
        stereo = array("h")
        for frame in range(6):
            stereo.extend([frame * 10, frame * 10 + 4])

        samples = self.mod.pcm16le_to_mono16k_samples(stereo.tobytes(), input_rate=48000, input_channels=2)

        self.assertEqual(list(samples), [2, 32])

    def test_openwakeword_detector_wraps_model_prediction(self):
        class FakeModel:
            def __init__(self, wakeword_models, inference_framework, **kwargs):
                self.wakeword_models = wakeword_models
                self.inference_framework = inference_framework
                self.kwargs = kwargs

            def predict(self, samples):
                return {"hey_jarvis": 0.72}

        detector = self.mod.OpenWakeWordDetector(
            "/opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx",
            threshold=0.6,
            model_factory=FakeModel,
            path_exists=lambda _path: True,
        )

        result = detector.predict([0, 1, 2])

        self.assertTrue(result["detected"])
        self.assertEqual(result["label"], "hey_jarvis")
        self.assertEqual(result["score"], 0.72)
        self.assertEqual(detector.model.inference_framework, "onnx")
        self.assertEqual(
            detector.model.kwargs["melspec_model_path"],
            "/opt/smartlab-voice/wakewords/melspectrogram.onnx",
        )
        self.assertEqual(
            detector.model.kwargs["embedding_model_path"],
            "/opt/smartlab-voice/wakewords/embedding_model.onnx",
        )

    def test_detect_openwakeword_in_chunks_detects_local_model(self):
        events = []
        pcm = array("h")
        for frame in range(4800):
            pcm.extend([1000, 1004])
        args = self.mod.build_parser().parse_args(
            [
                "--wake-mode",
                "openwakeword",
                "--openwakeword-model",
                "/opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx",
                "--openwakeword-threshold",
                "0.6",
                "--openwakeword-frame-ms",
                "100",
            ]
        )

        class FakeDetector:
            def __init__(self, model_path, threshold):
                events.append(("detector", model_path, threshold))

            def predict(self, samples):
                events.append(("predict", len(samples)))
                return {"detected": True, "label": "hey_jarvis", "score": 0.9}

        def fake_chunks(max_seconds, device, rate, channels, frame_ms):
            events.append(("chunks", max_seconds, device, rate, channels, frame_ms))
            yield pcm.tobytes()

        result = self.mod.detect_openwakeword_in_chunks(
            args,
            detector_factory=FakeDetector,
            chunk_iter=fake_chunks,
        )

        self.assertTrue(result["detected"])
        self.assertEqual(result["label"], "hey_jarvis")
        self.assertEqual(
            events,
            [
                ("detector", "/opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx", 0.6),
                ("chunks", 2, "hw:0,0", 48000, 2, 100),
                ("predict", 1600),
            ],
        )

    def test_iter_arecord_pcm_chunks_waits_after_killing_stubborn_process(self):
        class StubbornProcess:
            def __init__(self):
                self.stdout = io.BytesIO((100).to_bytes(2, "little", signed=True) * 10)
                self.terminated = False
                self.killed = False
                self.waits = []

            def terminate(self):
                self.terminated = True

            def kill(self):
                self.killed = True

            def wait(self, timeout=None):
                self.waits.append(timeout)
                if len(self.waits) == 1:
                    raise subprocess.TimeoutExpired("arecord", timeout)
                return 0

        process = StubbornProcess()

        chunks = list(
            self.mod.iter_arecord_pcm_chunks(
                max_seconds=0.01,
                device="hw:0,0",
                rate=1000,
                channels=1,
                frame_ms=10,
                popen=lambda *_args, **_kwargs: process,
            )
        )

        self.assertEqual(len(chunks), 1)
        self.assertTrue(process.terminated)
        self.assertTrue(process.killed)
        self.assertEqual(process.waits, [1, 1])

    def test_play_ready_beeps_uses_aplay_device(self):
        calls = []

        def fake_runner(command, input=None, check=False):
            calls.append((command, input, check))

        self.mod.play_ready_beeps(count=3, device="hw:0,0", runner=fake_runner)

        self.assertEqual(calls[0][0], ["aplay", "-q", "-D", "hw:0,0", "-"])
        self.assertTrue(calls[0][1].startswith(b"RIFF"))
        self.assertTrue(calls[0][2])

    def test_run_once_beeps_before_recording_and_posting(self):
        events = []
        args = self.mod.build_parser().parse_args(
            [
                "--ready-beeps",
                "3",
                "--beep-device",
                "hw:0,0",
                "--pre-record-delay",
                "0.5",
                "--no-speak",
            ]
        )

        def fake_beeper(count, device):
            events.append(("beep", count, device))

        def fake_sleep(seconds):
            events.append(("sleep", seconds))

        def fake_recorder(duration, device, rate, channels):
            events.append(("record", duration, device, rate, channels))
            return b"RIFF"

        def fake_poster(agent_url, audio_bytes, speak=True):
            events.append(("post", agent_url, audio_bytes, speak))
            return {"success": True, "spoken_text": "ok"}

        exit_code = self.mod.run_once(
            args,
            recorder=fake_recorder,
            poster=fake_poster,
            beeper=fake_beeper,
            sleeper=fake_sleep,
            printer=lambda _message: None,
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            events,
            [
                ("beep", 3, "hw:0,0"),
                ("sleep", 0.5),
                ("record", 5, "hw:0,0", 48000, 2),
                ("post", "http://192.168.50.66:8765/api/audio", b"RIFF", False),
            ],
        )

    def test_derive_api_url_reuses_agent_host_for_transcribe_and_say(self):
        self.assertEqual(
            self.mod.derive_api_url("http://192.168.50.66:8765/api/audio", "/api/transcribe"),
            "http://192.168.50.66:8765/api/transcribe",
        )
        self.assertEqual(
            self.mod.derive_api_url("http://192.168.50.66:8765/api/audio", "/api/say"),
            "http://192.168.50.66:8765/api/say",
        )

    def test_contains_wake_word_accepts_hey_jarvis_aliases(self):
        words = self.mod.parse_wake_words("hey jarvis,jarvis")

        self.assertTrue(self.mod.contains_wake_word("Hey Jarvis 介绍一下实验室", words))
        self.assertTrue(self.mod.contains_wake_word("jarvis", words))
        self.assertFalse(self.mod.contains_wake_word("介绍一下实验室", words))

    def test_describe_wake_target_uses_openwakeword_model_name(self):
        args = self.mod.build_parser().parse_args(
            [
                "--wake-mode",
                "openwakeword",
                "--openwakeword-model",
                "/opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx",
            ]
        )

        self.assertEqual(self.mod.describe_wake_target(args, ["hey jarvis", "jarvis"]), "hey jarvis")

    def test_wake_loop_says_ack_then_records_command(self):
        events = []
        recordings = iter([b"wake-audio", b"command-audio"])
        args = self.mod.build_parser().parse_args(
            [
                "--wake-loop",
                "--wake-chunk-seconds",
                "2",
                "--wake-max-checks",
                "1",
                "--wake-reply",
                "你好主人",
            ]
        )

        def fake_recorder(duration, device, rate, channels):
            events.append(("record", duration, device, rate, channels))
            return next(recordings)

        def fake_transcriber(url, audio_bytes):
            events.append(("transcribe", url, audio_bytes))
            return {"success": True, "transcript": "Hey Jarvis"}

        def fake_sayer(url, text, kind="wake_ack", speak=True):
            events.append(("say", url, text, kind, speak))
            return {"success": True}

        def fake_poster(url, audio_bytes, speak=True):
            events.append(("post", url, audio_bytes, speak))
            return {"success": True, "spoken_text": "ok"}

        exit_code = self.mod.run_wake_loop(
            args,
            recorder=fake_recorder,
            transcriber=fake_transcriber,
            sayer=fake_sayer,
            poster=fake_poster,
            sleeper=lambda _seconds: None,
            printer=lambda _message: None,
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            events,
            [
                ("record", 2, "hw:0,0", 48000, 2),
                ("transcribe", "http://192.168.50.66:8765/api/transcribe", b"wake-audio"),
                ("say", "http://192.168.50.66:8765/api/say", "你好主人", "wake_ack", True),
                ("record", 5, "hw:0,0", 48000, 2),
                ("post", "http://192.168.50.66:8765/api/audio", b"command-audio", True),
            ],
        )

    def test_wake_loop_uses_vad_command_recorder_when_enabled(self):
        events = []
        args = self.mod.build_parser().parse_args(
            [
                "--wake-loop",
                "--vad-command",
                "--wake-max-checks",
                "1",
            ]
        )

        def fake_recorder(duration, device, rate, channels):
            events.append(("wake-record", duration, device, rate, channels))
            return b"wake-audio"

        def fake_vad_recorder(args):
            events.append(("vad-record", args.vad_max_seconds, args.vad_silence_seconds))
            return b"command-vad"

        def fake_transcriber(url, audio_bytes):
            events.append(("transcribe", audio_bytes))
            return {"success": True, "transcript": "Hey Jarvis"}

        def fake_sayer(url, text, kind="wake_ack", speak=True):
            events.append(("say", text))
            return {"success": True}

        def fake_poster(url, audio_bytes, speak=True):
            events.append(("post", audio_bytes))
            return {"success": True}

        exit_code = self.mod.run_wake_loop(
            args,
            recorder=fake_recorder,
            vad_recorder=fake_vad_recorder,
            transcriber=fake_transcriber,
            sayer=fake_sayer,
            poster=fake_poster,
            sleeper=lambda _seconds: None,
            printer=lambda _message: None,
        )

        self.assertEqual(exit_code, 0)
        self.assertIn(("vad-record", 6.0, 0.8), events)
        self.assertIn(("post", b"command-vad"), events)

    def test_wake_loop_cools_down_after_command_to_avoid_echo_retrigger(self):
        events = []
        args = self.mod.build_parser().parse_args(
            [
                "--wake-loop",
                "--wake-max-checks",
                "1",
                "--post-command-cooldown",
                "2.5",
            ]
        )

        exit_code = self.mod.run_wake_loop(
            args,
            recorder=lambda *_args: b"wake-or-command",
            transcriber=lambda *_args: {"success": True, "transcript": "Hey Jarvis"},
            sayer=lambda *_args, **_kwargs: {"success": True},
            poster=lambda *_args, **_kwargs: {"success": True},
            sleeper=lambda seconds: events.append(("sleep", seconds)),
            printer=lambda _message: None,
        )

        self.assertEqual(exit_code, 0)
        self.assertIn(("sleep", 2.5), events)

    def test_wake_loop_skips_remote_transcribe_for_silent_wake_vad(self):
        events = []
        silent_wav = self.mod.build_wav_from_pcm(
            (0).to_bytes(2, "little", signed=True) * 160,
            rate=16000,
            channels=1,
        )
        args = self.mod.build_parser().parse_args(
            [
                "--wake-loop",
                "--wake-max-checks",
                "1",
                "--wake-vad-threshold",
                "500",
            ]
        )

        def fake_recorder(duration, device, rate, channels):
            events.append(("record", duration, device, rate, channels))
            return silent_wav

        def fail_transcriber(_url, _audio_bytes):
            raise AssertionError("silent wake chunks should not be sent to ASR")

        exit_code = self.mod.run_wake_loop(
            args,
            recorder=fake_recorder,
            transcriber=fail_transcriber,
            sleeper=lambda _seconds: None,
            printer=lambda _message: None,
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(events, [("record", 2, "hw:0,0", 48000, 2)])

    def test_wake_loop_retries_after_wake_recorder_failure(self):
        events = []
        attempts = {"count": 0}
        args = self.mod.build_parser().parse_args(
            [
                "--wake-loop",
                "--wake-max-checks",
                "2",
                "--wake-poll-delay",
                "0",
            ]
        )

        def flaky_recorder(duration, device, rate, channels):
            attempts["count"] += 1
            events.append(("record", attempts["count"], duration, device, rate, channels))
            if attempts["count"] == 1:
                raise subprocess.CalledProcessError(1, ["arecord"])
            return b"wake-audio"

        def fake_transcriber(url, audio_bytes):
            events.append(("transcribe", url, audio_bytes))
            return {"success": True, "transcript": "Hey Jarvis"}

        def fake_sayer(url, text, kind="wake_ack", speak=True):
            events.append(("say", url, text, kind, speak))
            return {"success": True}

        def fake_poster(url, audio_bytes, speak=True):
            events.append(("post", url, audio_bytes, speak))
            return {"success": True}

        exit_code = self.mod.run_wake_loop(
            args,
            recorder=flaky_recorder,
            transcriber=fake_transcriber,
            sayer=fake_sayer,
            poster=fake_poster,
            sleeper=lambda _seconds: None,
            printer=lambda _message: None,
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(events[0], ("record", 1, 2, "hw:0,0", 48000, 2))
        self.assertEqual(events[1], ("record", 2, 2, "hw:0,0", 48000, 2))
        self.assertIn(("post", "http://192.168.50.66:8765/api/audio", b"wake-audio", True), events)

    def test_wake_loop_uses_openwakeword_without_remote_transcribe(self):
        events = []
        args = self.mod.build_parser().parse_args(
            [
                "--wake-loop",
                "--wake-mode",
                "openwakeword",
                "--openwakeword-model",
                "/opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx",
                "--vad-command",
                "--wake-max-checks",
                "1",
            ]
        )

        def fake_local_wake_detector(args, detector=None):
            events.append(("local-wake", args.openwakeword_model))
            return {"detected": True, "label": "hey_jarvis", "score": 0.88}

        def fail_transcriber(_url, _audio_bytes):
            raise AssertionError("openwakeword mode should not call remote ASR for wake detection")

        def fake_sayer(url, text, kind="wake_ack", speak=True):
            events.append(("say", text, kind, speak))
            return {"success": True}

        def fake_vad_recorder(args):
            events.append(("vad-record", args.vad_command))
            return b"command"

        def fake_poster(url, audio_bytes, speak=True):
            events.append(("post", audio_bytes, speak))
            return {"success": True}

        exit_code = self.mod.run_wake_loop(
            args,
            transcriber=fail_transcriber,
            sayer=fake_sayer,
            poster=fake_poster,
            vad_recorder=fake_vad_recorder,
            local_wake_detector=fake_local_wake_detector,
            openwakeword_detector_factory=lambda _model_path, _threshold: object(),
            sleeper=lambda _seconds: None,
            printer=lambda _message: None,
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            events,
            [
                ("local-wake", "/opt/smartlab-voice/wakewords/hey_jarvis_v0.1.onnx"),
                ("say", self.mod.DEFAULT_WAKE_REPLY, "wake_ack", True),
                ("vad-record", True),
                ("post", b"command", True),
            ],
        )

    def test_wake_loop_reuses_openwakeword_detector(self):
        events = []
        args = self.mod.build_parser().parse_args(
            [
                "--wake-loop",
                "--wake-mode",
                "openwakeword",
                "--wake-max-checks",
                "2",
                "--wake-poll-delay",
                "0",
            ]
        )

        class FakeDetector:
            pass

        def fake_detector_factory(model_path, threshold):
            detector = FakeDetector()
            events.append(("factory", model_path, threshold, id(detector)))
            return detector

        def fake_local_wake_detector(args, detector=None):
            events.append(("local-wake", id(detector)))
            return {"detected": False, "label": "", "score": 0.0}

        exit_code = self.mod.run_wake_loop(
            args,
            local_wake_detector=fake_local_wake_detector,
            openwakeword_detector_factory=fake_detector_factory,
            sleeper=lambda _seconds: None,
            printer=lambda _message: None,
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(len([event for event in events if event[0] == "factory"]), 1)
        detector_id = events[0][3]
        self.assertEqual(events[1:], [("local-wake", detector_id), ("local-wake", detector_id)])

    def test_acquire_process_lock_raises_clear_error_when_busy(self):
        class FakeHandle:
            def __init__(self):
                self.closed = False

            def close(self):
                self.closed = True

            def fileno(self):
                return 7

        handle = FakeHandle()

        def busy_locker(_handle):
            raise BlockingIOError("locked")

        with self.assertRaises(self.mod.ProcessLockBusy):
            self.mod.acquire_process_lock(
                "/tmp/smartlab-voice.lock",
                opener=lambda *_args, **_kwargs: handle,
                locker=busy_locker,
            )
        self.assertTrue(handle.closed)

    def test_parse_response_prefers_transcript_and_spoken_text(self):
        body = b'{"success":true,"transcript":"\\u5f00\\u706f","spoken_text":"\\u597d\\u7684"}'

        summary = self.mod.parse_agent_response(body)

        self.assertEqual(summary["transcript"], "开灯")
        self.assertEqual(summary["spoken_text"], "好的")

    def test_post_audio_returns_json_error_for_http_error(self):
        def fake_urlopen(_request, timeout=0):
            raise HTTPError(
                "http://agent/api/audio",
                422,
                "Unprocessable Entity",
                hdrs=None,
                fp=io.BytesIO(b'{"success":false,"error":"empty transcript"}'),
            )

        result = self.mod.post_audio("http://agent/api/audio", b"RIFF", urlopen=fake_urlopen)

        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "empty transcript")


if __name__ == "__main__":
    unittest.main()

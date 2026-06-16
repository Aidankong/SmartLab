import unittest
import sys
import types

from services.llm_agent.asr import AsrUnavailable, FasterWhisperTranscriber, LazyTranscriber


class FakeTranscriber:
    def __init__(self):
        self.calls = []

    def transcribe_wav_bytes(self, audio_bytes):
        self.calls.append(audio_bytes)
        return "transcript"


class LazyTranscriberTests(unittest.TestCase):
    def test_factory_is_not_called_until_first_transcription(self):
        calls = []

        def factory():
            calls.append("called")
            return FakeTranscriber()

        transcriber = LazyTranscriber(factory)

        self.assertEqual(calls, [])
        self.assertFalse(transcriber.is_ready)
        self.assertEqual(transcriber.transcribe_wav_bytes(b"RIFF"), "transcript")
        self.assertEqual(calls, ["called"])
        self.assertTrue(transcriber.is_ready)

    def test_factory_error_becomes_asr_unavailable(self):
        def factory():
            raise RuntimeError("faster-whisper is not installed")

        transcriber = LazyTranscriber(factory)

        with self.assertRaises(AsrUnavailable):
            transcriber.transcribe_wav_bytes(b"RIFF")
        self.assertFalse(transcriber.is_ready)
        self.assertIn("faster-whisper", transcriber.last_error)

    def test_non_runtime_factory_error_becomes_asr_unavailable(self):
        def factory():
            raise ValueError("model cache missing")

        transcriber = LazyTranscriber(factory)

        with self.assertRaises(AsrUnavailable):
            transcriber.transcribe_wav_bytes(b"RIFF")
        self.assertIn("model cache missing", transcriber.last_error)

    def test_faster_whisper_transcriber_can_require_local_files_only(self):
        calls = {}

        class FakeWhisperModel:
            def __init__(self, *args, **kwargs):
                calls["args"] = args
                calls["kwargs"] = kwargs

        original = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = types.SimpleNamespace(WhisperModel=FakeWhisperModel)
        try:
            FasterWhisperTranscriber("base", "cpu", "int8", local_files_only=True)
        finally:
            if original is None:
                del sys.modules["faster_whisper"]
            else:
                sys.modules["faster_whisper"] = original

        self.assertEqual(calls["args"], ("base",))
        self.assertTrue(calls["kwargs"]["local_files_only"])


if __name__ == "__main__":
    unittest.main()

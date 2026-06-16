"""Optional ASR support for uploaded RK1126B command audio."""

from __future__ import annotations

import os
import tempfile


class AsrUnavailable(RuntimeError):
    """Raised when ASR is configured but the runtime cannot be loaded."""


class LazyTranscriber:
    """Create the real ASR model only when audio is first submitted."""

    def __init__(self, factory):
        self.factory = factory
        self._transcriber = None
        self.last_error = ""

    @property
    def is_ready(self) -> bool:
        return self._transcriber is not None

    def transcribe_wav_bytes(self, audio_bytes: bytes) -> str:
        return self._load().transcribe_wav_bytes(audio_bytes)

    def _load(self):
        if self._transcriber is not None:
            return self._transcriber
        try:
            self._transcriber = self.factory()
            self.last_error = ""
            return self._transcriber
        except Exception as exc:
            self.last_error = str(exc)
            raise AsrUnavailable(str(exc)) from exc


class FasterWhisperTranscriber:
    """Lazy faster-whisper wrapper.

    The dependency is optional so text-only control can run without installing
    ASR packages. `/api/audio` reports unavailable when this wrapper cannot be
    constructed.
    """

    def __init__(
        self,
        model_size: str = "base",
        device: str = "cpu",
        compute_type: str = "int8",
        local_files_only: bool = True,
    ):
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError("faster-whisper is not installed") from exc

        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.local_files_only = bool(local_files_only)
        self.model = WhisperModel(
            model_size,
            device=device,
            compute_type=compute_type,
            local_files_only=self.local_files_only,
        )

    def transcribe_wav_bytes(self, audio_bytes: bytes) -> str:
        if not audio_bytes:
            return ""

        fd, path = tempfile.mkstemp(prefix="smartlab-command-", suffix=".wav")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(audio_bytes)
            segments, _info = self.model.transcribe(path, language="zh", beam_size=5)
            return "".join(segment.text for segment in segments).strip()
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass


def build_transcriber(config, enabled: bool = True):
    if not enabled:
        return None
    return LazyTranscriber(
        lambda: FasterWhisperTranscriber(
            config.asr_model,
            config.asr_device,
            config.asr_compute_type,
            local_files_only=config.asr_local_files_only,
        )
    )

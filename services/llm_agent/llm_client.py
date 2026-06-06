"""Ollama client for local Qwen models."""

from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class OllamaClient:
    """Minimal Ollama HTTP client without external Python dependencies."""

    def __init__(self, base_url: str, model: str, timeout_seconds: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def generate_json(self, prompt: str) -> str | dict:
        return self._generate(prompt, response_format="json")

    def generate_text(self, prompt: str) -> str:
        response = self._generate(prompt)
        return str(response)

    def _generate(self, prompt: str, response_format: str | None = None) -> str:
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": 0.1,
                "num_ctx": 4096,
            },
        }
        if response_format:
            payload["format"] = response_format

        request = Request(
            f"{self.base_url}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(f"Ollama HTTP {exc.code}: {exc.reason}") from exc
        except URLError as exc:
            raise RuntimeError(f"Ollama connection failed: {exc.reason}") from exc
        except OSError as exc:
            raise RuntimeError(f"Ollama request failed: {exc}") from exc

        return str(data.get("response", "")).strip()

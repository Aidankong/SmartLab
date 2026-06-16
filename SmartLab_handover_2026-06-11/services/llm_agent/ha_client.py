"""Small Home Assistant REST client used by the LLM agent."""

from __future__ import annotations

import json
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen as default_urlopen


class HomeAssistantClient:
    """Call Home Assistant services through its REST API."""

    def __init__(
        self,
        base_url: str,
        token: str,
        light_webhooks: dict[str, str] | None = None,
        timeout_seconds: float = 10.0,
        urlopen: Callable | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.light_webhooks = dict(light_webhooks or {})
        self.timeout_seconds = timeout_seconds
        self.urlopen = urlopen or default_urlopen

    def call_service(
        self,
        domain: str,
        service: str,
        entity_id: str,
        data: dict | None = None,
    ) -> dict:
        if not self.token:
            webhook_result = self._call_light_webhook(domain, service, entity_id)
            if webhook_result is not None:
                return webhook_result
            return {
                "success": False,
                "error": "SMARTLAB_HA_TOKEN is required for Home Assistant control",
            }

        payload = {"entity_id": entity_id}
        if data:
            payload.update(data)

        request = Request(
            f"{self.base_url}/api/services/{domain}/{service}",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with self.urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read()
                return {
                    "success": 200 <= getattr(response, "status", 200) < 300,
                    "status": getattr(response, "status", 200),
                    "data": _load_json(body),
                }
        except HTTPError as exc:
            return {"success": False, "status": exc.code, "error": f"HA HTTP {exc.code}: {exc.reason}"}
        except URLError as exc:
            return {"success": False, "error": f"HA connection failed: {exc.reason}"}
        except OSError as exc:
            return {"success": False, "error": f"HA request failed: {exc}"}

    def _call_light_webhook(self, domain: str, service: str, entity_id: str) -> dict | None:
        if domain != "switch" or service not in {"turn_on", "turn_off"}:
            return None
        state = "on" if service == "turn_on" else "off"
        webhook_id = self.light_webhooks.get(f"{entity_id}:{state}")
        if not webhook_id:
            return None

        payload = {"domain": domain, "service": service, "entity_id": entity_id}
        request = Request(
            f"{self.base_url}/api/webhook/{webhook_id}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self.urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read()
                return {
                    "success": 200 <= getattr(response, "status", 200) < 300,
                    "status": getattr(response, "status", 200),
                    "data": _load_json(body),
                    "auth": "webhook",
                    "webhook_id": webhook_id,
                }
        except HTTPError as exc:
            return {"success": False, "status": exc.code, "error": f"HA webhook HTTP {exc.code}: {exc.reason}"}
        except URLError as exc:
            return {"success": False, "error": f"HA webhook connection failed: {exc.reason}"}
        except OSError as exc:
            return {"success": False, "error": f"HA webhook request failed: {exc}"}

    def get_state(self, entity_id: str) -> dict:
        if not self.token:
            return {
                "success": False,
                "error": "SMARTLAB_HA_TOKEN is required for Home Assistant state queries",
            }

        request = Request(
            f"{self.base_url}/api/states/{entity_id}",
            headers={"Authorization": f"Bearer {self.token}"},
            method="GET",
        )

        try:
            with self.urlopen(request, timeout=self.timeout_seconds) as response:
                data = _load_json(response.read())
                return {
                    "success": 200 <= getattr(response, "status", 200) < 300,
                    "state": data.get("state"),
                    "attributes": data.get("attributes", {}),
                    "data": data,
                }
        except HTTPError as exc:
            return {"success": False, "status": exc.code, "error": f"HA HTTP {exc.code}: {exc.reason}"}
        except URLError as exc:
            return {"success": False, "error": f"HA connection failed: {exc.reason}"}
        except OSError as exc:
            return {"success": False, "error": f"HA request failed: {exc}"}


def _load_json(body: bytes) -> dict | list:
    if not body:
        return {}
    try:
        return json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        return {"raw": body.decode("utf-8", errors="replace")}

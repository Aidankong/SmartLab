#!/usr/bin/env python3
"""SmartLab face review clients used by the Windows maintenance GUI."""

import base64
import json
import urllib.parse
import urllib.request


DEFAULT_FACE_API_BASE = "http://192.168.50.50:5000"


class FaceClientError(RuntimeError):
    pass


class FaceHttpClient:
    def __init__(self, base_url=DEFAULT_FACE_API_BASE, timeout=8):
        self.base_url = str(base_url or DEFAULT_FACE_API_BASE).rstrip("/")
        self.timeout = float(timeout)

    def url(self, path, query=None):
        target = self.base_url + path
        if query:
            target += "?" + urllib.parse.urlencode(query)
        return target

    def request_json(self, path, method="GET", payload=None, query=None):
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.url(path, query=query), data=data, headers=headers, method=method)
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
        return json.loads(body) if body else {"ok": True}

    def request_bytes(self, path):
        request = urllib.request.Request(self.url(path), headers={"Accept": "image/jpeg"}, method="GET")
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return response.read()

    def list_events(self, status="all", limit=50):
        return self.request_json("/api/faces/events", query={"status": status, "limit": str(limit)})

    def list_people(self):
        return self.request_json("/api/faces/people")

    def get_thumb(self, event_id):
        return self.request_bytes(f"/api/faces/events/{urllib.parse.quote(str(event_id))}/thumb")

    def get_image(self, event_id):
        return self.request_bytes(f"/api/faces/events/{urllib.parse.quote(str(event_id))}/image")

    def preview_annotations(self, items):
        return self.request_json("/api/faces/annotations/preview", method="POST", payload={"items": list(items)})

    def apply_annotations(self, items):
        return self.request_json("/api/faces/annotations/apply", method="POST", payload={"items": list(items)})

    def maintenance_status(self):
        return self.request_json("/api/maintenance/status")

    def service_status(self, module="all"):
        return self.request_json("/api/maintenance/service/status", query={"module": str(module or "all")})

    def restart_service(self, module):
        return self.request_json("/api/maintenance/service/restart", method="POST", payload={"module": str(module)})

    def get_announcement_config(self):
        return self.request_json("/api/faces/announcement-config")

    def set_announcement_config(self, known_spoken_text=None, unknown_spoken_enabled=None, unknown_spoken_text=None):
        payload = {}
        if known_spoken_text is not None:
            payload["known_spoken_text"] = str(known_spoken_text)
        if unknown_spoken_enabled is not None:
            payload["unknown_spoken_enabled"] = bool(unknown_spoken_enabled)
        if unknown_spoken_text is not None:
            payload["unknown_spoken_text"] = str(unknown_spoken_text)
        return self.request_json("/api/faces/announcement-config", method="POST", payload=payload)

    def set_person_announcement(self, person, text):
        return self.request_json("/api/faces/people/announcement", method="POST", payload={"person": str(person), "greeting": str(text)})


class FaceSerialClient:
    def __init__(self, shell):
        self.shell = shell

    def list_events(self, status="all", limit=50):
        return self.shell.run_json(["face", "events", "--status", status, "--limit", str(limit)])

    def list_people(self):
        return self.shell.run_json(["face", "people"])

    def get_thumb(self, event_id):
        payload = self.shell.run_json(["face", "thumb", "--event-id", str(event_id)])
        if not payload.get("ok"):
            raise FaceClientError(payload.get("error", "thumb unavailable"))
        return base64.b64decode(payload.get("image_base64", ""))

    def get_image(self, event_id):
        return self.get_thumb(event_id)

    def preview_annotations(self, items):
        return {"ok": True, "items": [{"ok": True, **item} for item in items]}

    def apply_annotations(self, items):
        return self.shell.run_json(["face", "apply", "--items-json", json.dumps(list(items), ensure_ascii=False)])

    def get_announcement_config(self):
        return self.shell.run_json(["face", "announcement", "show"])

    def set_announcement_config(self, known_spoken_text=None, unknown_spoken_enabled=None, unknown_spoken_text=None):
        parts = ["face", "announcement", "set"]
        if known_spoken_text is not None:
            parts.extend(["--known-text", str(known_spoken_text)])
        if unknown_spoken_enabled is not None:
            parts.extend(["--unknown-enabled", "1" if bool(unknown_spoken_enabled) else "0"])
        if unknown_spoken_text is not None:
            parts.extend(["--unknown-text", str(unknown_spoken_text)])
        return self.shell.run_json(parts)

    def set_person_announcement(self, person, text):
        return self.shell.run_json(["face", "person-announcement", "set", "--person", str(person), "--text", str(text)])


class AnnotationQueue:
    def __init__(self):
        self.items = []

    def add(self, item):
        event_id = str(item.get("event_id", "")).strip()
        action = str(item.get("action", "")).strip()
        if not event_id or not action:
            raise ValueError("event_id and action are required")
        self.items = [existing for existing in self.items if existing.get("event_id") != event_id]
        self.items.append(dict(item))

    def remove_event_ids(self, event_ids):
        event_ids = {str(event_id) for event_id in event_ids}
        self.items = [item for item in self.items if str(item.get("event_id")) not in event_ids]

    def clear(self):
        self.items = []

    def to_payload(self):
        return {"items": list(self.items)}

import base64
import importlib.util
import json
import unittest
from pathlib import Path
from unittest import mock


MODULE_PATH = Path(__file__).resolve().parents[1] / "smartlab_face_client.py"


def load_module():
    spec = importlib.util.spec_from_file_location("smartlab_face_client", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeHttpResponse:
    def __init__(self, body, headers=None):
        self.body = body
        self.headers = headers or {"Content-Type": "application/json"}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return self.body


class FakeShell:
    def __init__(self):
        self.commands = []

    def run_json(self, parts):
        self.commands.append(parts)
        if parts[:2] == ["face", "thumb"]:
            return {"ok": True, "image_base64": base64.b64encode(b"thumb").decode("ascii")}
        return {"ok": True, "parts": parts}


class SmartLabFaceClientTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_default_http_client_points_to_orange_pi_hub(self):
        client = self.mod.FaceHttpClient("")

        self.assertEqual(client.base_url, "http://192.168.50.50:5000")

    def test_http_client_lists_events_with_status_and_limit(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["timeout"] = timeout
            return FakeHttpResponse(b'{"ok":true,"events":[]}')

        client = self.mod.FaceHttpClient("http://board:5000")
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = client.list_events(status="unknown", limit=7)

        self.assertTrue(result["ok"])
        self.assertEqual(captured["url"], "http://board:5000/api/faces/events?status=unknown&limit=7")

    def test_http_client_posts_annotation_payload(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return FakeHttpResponse(b'{"ok":true,"results":[]}')

        client = self.mod.FaceHttpClient("http://board:5000")
        items = [{"event_id": "event-1", "action": "keep_unknown"}]
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = client.apply_annotations(items)

        self.assertTrue(result["ok"])
        self.assertEqual(captured["url"], "http://board:5000/api/faces/annotations/apply")
        self.assertEqual(captured["body"], {"items": items})

    def test_http_client_reads_maintenance_status_and_restarts_service(self):
        captured = []

        def fake_urlopen(request, timeout):
            captured.append((request.full_url, request.get_method(), request.data))
            if request.full_url.endswith("/api/maintenance/status"):
                return FakeHttpResponse(b'{"ok":true,"wifi":{"ip":"192.168.50.50/24"}}')
            body = json.loads(request.data.decode("utf-8"))
            self.assertEqual(body, {"module": "voice"})
            return FakeHttpResponse(b'{"ok":true,"module":"voice"}')

        client = self.mod.FaceHttpClient("http://board:5000")
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            status = client.maintenance_status()
            restart = client.restart_service("voice")

        self.assertTrue(status["ok"])
        self.assertTrue(restart["ok"])
        self.assertEqual(captured[0][:2], ("http://board:5000/api/maintenance/status", "GET"))
        self.assertEqual(captured[1][:2], ("http://board:5000/api/maintenance/service/restart", "POST"))

    def test_http_client_reads_and_writes_announcement_settings(self):
        captured = []

        def fake_urlopen(request, timeout):
            captured.append((request.full_url, request.get_method(), request.data))
            return FakeHttpResponse(b'{"ok":true,"config":{"known_spoken_text":"welcome"}}')

        client = self.mod.FaceHttpClient("http://board:5000")
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            config = client.get_announcement_config()
            changed = client.set_announcement_config(
                known_spoken_text="欢迎回来",
                unknown_spoken_enabled=False,
                unknown_spoken_text="有人来了",
            )

        self.assertTrue(config["ok"])
        self.assertTrue(changed["ok"])
        self.assertEqual(captured[0][:2], ("http://board:5000/api/faces/announcement-config", "GET"))
        self.assertEqual(captured[1][:2], ("http://board:5000/api/faces/announcement-config", "POST"))
        self.assertEqual(
            json.loads(captured[1][2].decode("utf-8")),
            {"known_spoken_text": "欢迎回来", "unknown_spoken_enabled": False, "unknown_spoken_text": "有人来了"},
        )

    def test_http_client_sets_person_announcement(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return FakeHttpResponse(b'{"ok":true,"person":"Aidan"}')

        client = self.mod.FaceHttpClient("http://board:5000")
        with mock.patch.object(self.mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = client.set_person_announcement("Aidan", "欢迎回来，实验室已准备好")

        self.assertTrue(result["ok"])
        self.assertEqual(captured["url"], "http://board:5000/api/faces/people/announcement")
        self.assertEqual(captured["body"], {"person": "Aidan", "greeting": "欢迎回来，实验室已准备好"})

    def test_serial_client_uses_smartlabctl_parts_and_decodes_thumb(self):
        shell = FakeShell()
        client = self.mod.FaceSerialClient(shell)

        events = client.list_events(status="unknown", limit=5)
        thumb = client.get_thumb("event-1")

        self.assertTrue(events["ok"])
        self.assertEqual(shell.commands[0], ["face", "events", "--status", "unknown", "--limit", "5"])
        self.assertEqual(shell.commands[1], ["face", "thumb", "--event-id", "event-1"])
        self.assertEqual(thumb, b"thumb")

    def test_serial_client_uses_announcement_commands(self):
        shell = FakeShell()
        client = self.mod.FaceSerialClient(shell)

        client.get_announcement_config()
        client.set_announcement_config("欢迎回来", False, "有人来了")
        client.set_person_announcement("Aidan", "欢迎回来，实验室已准备好")

        self.assertEqual(shell.commands[-3], ["face", "announcement", "show"])
        self.assertEqual(
            shell.commands[-2],
            ["face", "announcement", "set", "--known-text", "欢迎回来", "--unknown-enabled", "0", "--unknown-text", "有人来了"],
        )
        self.assertEqual(
            shell.commands[-1],
            ["face", "person-announcement", "set", "--person", "Aidan", "--text", "欢迎回来，实验室已准备好"],
        )

    def test_annotation_queue_builds_payload_and_removes_applied_items(self):
        queue = self.mod.AnnotationQueue()
        queue.add({"event_id": "event-1", "action": "keep_unknown"})
        queue.add({"event_id": "event-2", "action": "delete_event"})

        payload = queue.to_payload()
        queue.remove_event_ids({"event-1"})

        self.assertEqual(payload, {"items": [{"event_id": "event-1", "action": "keep_unknown"}, {"event_id": "event-2", "action": "delete_event"}]})
        self.assertEqual(queue.items, [{"event_id": "event-2", "action": "delete_event"}])


if __name__ == "__main__":
    unittest.main()

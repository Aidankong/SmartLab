import importlib.util
import http.client
import json
import os
import subprocess
import tempfile
import threading
import unittest
import urllib.error
from collections.abc import Mapping
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "smartlab_web_console.py"
SMARTLAB_ENV_KEYS = (
    "SMARTLAB_CONSOLE_HOST",
    "SMARTLAB_CONSOLE_PORT",
    "SMARTLAB_FACE_API",
    "SMARTLAB_HA_BASE",
    "SMARTLAB_ANNOUNCEMENTS_CONFIG",
    "SMARTLAB_CONSOLE_ADMIN_TOKEN",
    "SMARTLAB_MQTT_HOST",
    "SMARTLAB_MQTT_PORT",
    "SMARTLAB_MQTT_TTS_TOPIC",
)


def load_module(environ=None):
    original = {key: os.environ.get(key) for key in SMARTLAB_ENV_KEYS}
    try:
        for key in SMARTLAB_ENV_KEYS:
            os.environ.pop(key, None)
        if environ:
            os.environ.update(environ)
        spec = importlib.util.spec_from_file_location("smartlab_web_console", MODULE_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class SmartLabWebConsoleScaffoldTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_static_shell_contains_required_sections(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")

        self.assertIn("SmartLab 控制台", html)
        for section_id in (
            "overview",
            "faces",
            "announcements",
            "device",
            "diagnostics",
        ):
            self.assertIn(f'id="{section_id}"', html)

    def test_overview_and_diagnostics_task8_markup_exists(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")

        self.assertIn('id="refreshHealth" class="button primary"', html)
        self.assertIn(">刷新状态</button>", html)
        self.assertIn('id="overviewGrid" class="grid overview-grid"', html)
        self.assertIn('id="openHomeAssistant"', html)
        self.assertIn('target="_blank"', html)
        self.assertIn('rel="noopener noreferrer"', html)
        self.assertIn("<h2>最近事件</h2>", html)
        self.assertIn('id="recentEvents"', html)
        self.assertIn('id="refreshDiagnostics" class="button primary"', html)
        self.assertIn(">生成诊断</button>", html)
        self.assertIn('id="diagnosticsOutput" class="log-box"', html)
        self.assertIn("尚未生成诊断", html)

    def test_camera_live_modal_markup_css_and_js_contract_exists(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        css = (static_dir / "styles.css").read_text(encoding="utf-8")
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        for element_id in (
            "openCameraLive",
            "cameraLiveDialog",
            "cameraLiveImage",
            "cameraLiveStatus",
            "closeCameraLive",
            "cameraRotationControls",
            "recommendCameraRotation",
        ):
            self.assertIn(f'id="{element_id}"', html)
        for degrees in (0, 90, 180, 270):
            self.assertIn(f'data-camera-rotate="{degrees}"', html)
        self.assertIn('role="dialog"', html)
        self.assertIn('aria-modal="true"', html)
        self.assertIn('hidden', html)
        for selector in (
            ".camera-modal-backdrop",
            ".camera-modal",
            ".camera-live-frame",
            ".camera-live-frame img",
        ):
            self.assertIn(selector, css)
        for function_name in (
            "openCameraLive",
            "closeCameraLive",
            "refreshCameraLiveFrame",
            "updateCameraFrameAspect",
            "loadCameraConfig",
            "setCameraRotation",
        ):
            self.assertIn(f"function {function_name}(", js)
        self.assertIn("/api/console/camera/snapshot", js)
        self.assertIn("/api/console/camera/config", js)
        self.assertIn("naturalWidth", js)
        self.assertIn("--camera-live-aspect", js)
        self.assertIn("camera-portrait", js)
        self.assertIn("camera-landscape", js)

    def test_manual_face_upload_markup_css_and_js_contract_exists(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        css = (static_dir / "styles.css").read_text(encoding="utf-8")
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        for element_id in (
            "manualFaceUpload",
            "uploadPerson",
            "uploadNewPerson",
            "uploadGreeting",
            "facePhotoUpload",
            "uploadFaceSample",
            "captureCurrentFrameSample",
            "faceUploadStatus",
        ):
            self.assertIn(f'id="{element_id}"', html)
        self.assertIn('type="file"', html)
        self.assertIn('accept="image/*"', html)
        self.assertIn(".manual-upload-panel", css)
        self.assertIn(".manual-upload-actions", css)
        self.assertIn("function renderUploadPeople(", js)
        self.assertIn("async function uploadFaceSample(", js)
        self.assertIn("async function captureCurrentFrameSample(", js)
        self.assertIn("/api/console/camera/snapshot", js)
        self.assertIn("/api/console/faces/register", js)
        self.assertIn("aspect-ratio: var(--camera-live-aspect", css)
        self.assertIn("setInterval", js)
        self.assertIn("clearInterval", js)

    def test_console_js_registers_current_camera_frame_as_face_sample(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.value = "";
    this.textContent = "";
    this.className = "";
    this.disabled = false;
    this.attributes = {{}};
    this.listeners = {{}};
    this.files = [];
    this.classList = {{ toggle() {{}}, remove() {{}}, add() {{}}, contains() {{ return false; }} }};
  }}
  addEventListener(type, listener) {{ this.listeners[type] = listener; }}
  setAttribute(name, value) {{ this.attributes[name] = String(value); }}
  removeAttribute(name) {{ delete this.attributes[name]; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

class TestFormData {{
  constructor() {{ this.entries = []; }}
  append(name, value, filename) {{
    this.entries.push({{
      name,
      valueType: value && value.type ? value.type : typeof value,
      valueText: typeof value === "string" ? value : "",
      filename: filename || ""
    }});
  }}
}}

const calls = [];
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  FormData: TestFormData,
  localStorage: {{ getItem() {{ return null; }}, setItem() {{}}, removeItem() {{}} }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }},
  fetch: async (path, options = {{}}) => {{
    calls.push({{ path, method: options.method || "GET", headers: options.headers || {{}}, body: options.body || null }});
    if (String(path).startsWith("/api/console/camera/snapshot")) {{
      return {{ ok: true, status: 200, blob: async () => ({{ type: "image/jpeg", size: 2048 }}) }};
    }}
    if (path === "/api/console/faces/register") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true, name: "aidan", faces: 1 }}) }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  element("#adminToken").value = "face-token";
  element("#uploadPerson").value = "aidan";
  element("#uploadGreeting").value = "欢迎回来";
  context.refreshFaces = async () => calls.push({{ path: "refreshFaces" }});
  await context.captureCurrentFrameSample();
  const registerCall = calls.find((call) => call.path === "/api/console/faces/register");
  process.stdout.write(JSON.stringify({{
    paths: calls.map((call) => call.path),
    registerHeaders: registerCall.headers,
    formEntries: registerCall.body.entries,
    statusText: element("#faceUploadStatus").textContent,
    buttonDisabled: element("#captureCurrentFrameSample").disabled
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertTrue(payload["paths"][0].startswith("/api/console/camera/snapshot"))
        self.assertIn("/api/console/faces/register", payload["paths"])
        self.assertIn("refreshFaces", payload["paths"])
        self.assertEqual(payload["registerHeaders"]["X-SmartLab-Admin-Token"], "face-token")
        self.assertIn({"name": "name", "valueType": "string", "valueText": "aidan", "filename": ""}, payload["formEntries"])
        self.assertIn({"name": "greeting", "valueType": "string", "valueText": "欢迎回来", "filename": ""}, payload["formEntries"])
        self.assertIn(
            {"name": "image", "valueType": "image/jpeg", "valueText": "", "filename": "current-camera-frame.jpg"},
            payload["formEntries"],
        )
        self.assertFalse(payload["buttonDisabled"])
        self.assertIn("1", payload["statusText"])

    def test_css_uses_non_marketing_operational_layout(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        css = (static_dir / "styles.css").read_text(encoding="utf-8")

        self.assertIn(".status-bar", css)
        self.assertIn(".data-table", css)
        self.assertIn(".button {", css)
        self.assertIn(".button.primary {", css)
        self.assertIn(".badge-ok {", css)
        self.assertIn(".toolbar {", css)
        self.assertIn(".log-box {", css)
        self.assertNotIn("hero", css.lower())

    def test_static_shell_exposes_accessible_tab_semantics(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")

        self.assertIn('role="tablist"', html)
        for section_id in (
            "overview",
            "faces",
            "announcements",
            "device",
            "diagnostics",
        ):
            tab_id = f"{section_id}Tab"
            self.assertIn(f'id="{tab_id}"', html)
            self.assertIn('role="tab"', html)
            self.assertIn(f'aria-controls="{section_id}"', html)
            self.assertIn(f'id="{section_id}"', html)
            self.assertIn('role="tabpanel"', html)
            self.assertIn(f'aria-labelledby="{tab_id}"', html)
        self.assertIn('data-tab="overview" aria-selected="true"', html)
        self.assertIn('data-tab="faces" aria-selected="false"', html)
        self.assertIn('id="facesTab" type="button" data-tab="faces"', html)
        self.assertIn(">人脸标注</button>", html)
        self.assertNotIn(">人脸事件</button>", html)
        self.assertIn('id="faces" class="page" role="tabpanel"', html)
        self.assertIn("hidden", html)

    def test_connection_status_is_announced_to_assistive_technology(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")

        self.assertIn(
            'id="connectionStatus" class="badge badge-muted" role="status"',
            html,
        )

    def test_app_tabs_update_aria_and_hidden_state(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        self.assertIn('button.setAttribute("aria-selected"', js)
        self.assertIn("page.hidden =", js)
        self.assertIn('addEventListener("keydown"', js)
        for key in ("ArrowRight", "ArrowLeft", "Home", "End"):
            self.assertIn(key, js)
        self.assertIn(".focus()", js)

    def test_app_preserves_fetch_error_message_after_degraded_render(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        self.assertIn("function renderOverview(health, lastRefreshText)", js)
        self.assertIn("renderOverview(", js)
        self.assertIn("刷新失败：", js)
        self.assertIn("error.message", js)
        self.assertNotIn('setText("#lastRefresh", error.message)', js)

    def test_app_exposes_task8_overview_diagnostics_behaviors(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        self.assertIn("function escapeHtml", js)
        self.assertIn("function badge(status)", js)
        self.assertIn("badge-ok", js)
        self.assertIn("badge-danger", js)
        self.assertIn("function renderOverview(health, lastRefreshText)", js)
        self.assertIn("function renderHomeAssistantCard(", js)
        self.assertIn("function setHomeAssistantLink(", js)
        self.assertIn("function isHttpUrl(", js)
        self.assertIn("function refreshHealth()", js)
        self.assertIn('apiJson("/api/console/health", {}, true)', js)
        self.assertIn('qs("#openHomeAssistant")', js)
        self.assertIn('rel="noopener noreferrer"', js)
        self.assertIn('target="_blank"', js)
        self.assertIn("function refreshDiagnostics()", js)
        self.assertIn('apiJson("/api/console/diagnostics", {}, true)', js)
        self.assertIn("JSON.stringify", js)
        self.assertIn("诊断失败：", js)
        self.assertIn('qs("#refreshHealth")', js)
        self.assertIn('qs("#refreshDiagnostics")', js)

    def test_console_js_updates_homeassistant_link_from_health_payload(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.href = "";
    this.attributes = {{}};
    this.classList = {{
      classes: new Set(["disabled"]),
      add(name) {{ this.classes.add(name); }},
      remove(name) {{ this.classes.delete(name); }},
      toggle(name, value) {{ value ? this.classes.add(name) : this.classes.delete(name); }},
      contains(name) {{ return this.classes.has(name); }}
    }};
  }}
  setAttribute(name, value) {{ this.attributes[name] = String(value); }}
  removeAttribute(name) {{ delete this.attributes[name]; if (name === "href") this.href = ""; }}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const context = {{
  console,
  Date,
  JSON,
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }},
  localStorage: {{ getItem() {{ return null; }}, setItem() {{}}, removeItem() {{}} }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);
context.renderOverview({{
  ok: true,
  orange_pi: {{ status: "ok", ip: "192.168.50.55", uptime: "up" }},
  homeassistant: {{
    status: "auth_required",
    url: "http://192.168.50.55:8123",
    configured_url: "http://127.0.0.1:8123",
    http_status: 401
  }},
  face: {{ status: "ok", detector: {{}}, roi: {{}} }}
}}, "fresh");

process.stdout.write(JSON.stringify({{
  href: element("#openHomeAssistant").href,
  ariaDisabled: element("#openHomeAssistant").attributes["aria-disabled"],
  disabled: element("#openHomeAssistant").classList.contains("disabled"),
  overviewHtml: element("#overviewGrid").innerHTML
}}));
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(payload["href"], "http://192.168.50.55:8123")
        self.assertEqual(payload["ariaDisabled"], "false")
        self.assertFalse(payload["disabled"])
        self.assertIn("Open HA", payload["overviewHtml"])
        self.assertIn("http://192.168.50.55:8123", payload["overviewHtml"])
        self.assertIn("http://127.0.0.1:8123", payload["overviewHtml"])
        self.assertIn("在线/需登录", payload["overviewHtml"])
        self.assertIn("在线，打开后用 HA 账号登录", payload["overviewHtml"])

    def test_faces_workbench_markup_exists(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")

        self.assertIn('id="faceFilters"', html)
        for status, label in (
            ("unknown", "未知"),
            ("known", "已知"),
            ("ignored", "忽略"),
            ("deleted", "删除"),
            ("all", "全部"),
        ):
            self.assertIn(f'data-status="{status}"', html)
            self.assertIn(f">{label}</button>", html)
        self.assertIn('class="active" data-status="unknown" aria-pressed="true"', html)
        for status in ("known", "ignored", "deleted", "all"):
            self.assertIn(f'data-status="{status}" aria-pressed="false"', html)
        self.assertIn('id="refreshFaces" class="button primary"', html)
        self.assertIn(">刷新人脸</button>", html)
        self.assertIn('class="face-workbench"', html)
        self.assertIn('id="faceEvents"', html)
        self.assertIn('id="facePreview" class="face-preview empty-state"', html)
        self.assertIn(">请选择事件</div>", html)
        self.assertIn('id="existingPerson"', html)
        self.assertIn('id="newPerson"', html)
        for action, label in (
            ("assign_existing", "归入已有"),
            ("reassign", "重新归属"),
            ("create_person", "新建人员"),
            ("keep_unknown", "保持未知"),
            ("delete_event", "软删除"),
            ("mark_false_positive", "标为非人脸"),
        ):
            self.assertIn(f'data-action="{action}"', html)
            self.assertIn(f">{label}</button>", html)
        self.assertIn('id="annotationQueue"', html)
        self.assertIn('id="applyQueue"', html)
        self.assertIn(">同步标注</button>", html)
        self.assertIn('id="clearQueue"', html)
        self.assertIn(">清空队列</button>", html)
        self.assertIn('for="adminToken"', html)
        self.assertEqual(html.count('id="adminToken"'), 1)

    def test_faces_workbench_css_and_js_contract_exists(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        css = (static_dir / "styles.css").read_text(encoding="utf-8")
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        for selector in (
            ".face-workbench",
            ".segmented",
            ".event-row",
            ".event-row.active",
            ".event-thumb",
            ".face-preview img",
            ".action-grid",
            ".button.danger",
        ):
            self.assertIn(selector, css)
        self.assertIn("@media (max-width: 980px)", css)
        self.assertIn("grid-template-columns: repeat(3, minmax(0, 1fr))", css)

        for function_name in (
            "selectedEvent",
            "renderPeople",
            "renderEvents",
            "selectFaceEvent",
            "queueAnnotation",
            "removeQueuedAnnotation",
            "renderQueue",
            "refreshFaces",
            "applyQueue",
        ):
            self.assertIn(f"function {function_name}(", js)
        self.assertIn("Promise.all", js)
        self.assertIn('`/api/console/faces/events?status=${status}&limit=50`', js)
        self.assertIn('apiJson("/api/console/faces/people"', js)
        self.assertIn("encodeURIComponent", js)
        self.assertIn("/api/console/faces/annotations/apply", js)
        self.assertIn("escapeHtml", js)
        self.assertIn('qs("#refreshFaces")', js)
        self.assertIn('qs("#faceFilters")', js)
        self.assertIn('item.setAttribute("aria-pressed"', js)
        self.assertIn('qsa("[data-action]")', js)
        self.assertIn('qs("#applyQueue")', js)
        self.assertIn('qs("#clearQueue")', js)
        self.assertIn('data-remove-queue-item="${index}"', js)
        self.assertIn("aria-label=", js)
        self.assertIn('qs("#annotationQueue")?.addEventListener("click"', js)

    def test_announcements_and_device_task10_markup_exists(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")

        for element_id in (
            "adminToken",
            "defaultKnownText",
            "strangerEnabled",
            "strangerText",
            "personAnnouncements",
            "announcementStatus",
            "loadAnnouncements",
            "saveAnnouncements",
            "previewAnnouncement",
            "previewAnnouncementText",
            "networkSummary",
            "cameraSummary",
            "serviceRestartStatus",
            "refreshDevice",
        ):
            self.assertIn(f'id="{element_id}"', html)
        self.assertIn('type="password"', html)
        self.assertIn('autocomplete="off"', html)
        self.assertIn('data-service="face"', html)
        self.assertIn('data-service="web-console"', html)
        self.assertIn(
            '<label class="field-label" for="previewAnnouncementText">测试播报文案</label>',
            html,
        )
        self.assertNotIn('id="knownAnnouncement"', html)
        self.assertNotIn('id="strangerAnnouncement"', html)
        self.assertNotIn("sessionStorage", html)

    def test_announcements_and_device_task10_js_contract_exists(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        for function_name in (
            "loadAnnouncements",
            "renderAnnouncementConfig",
            "saveAnnouncements",
            "previewAnnouncement",
            "restartService",
            "renderDeviceSummary",
            "refreshDevice",
            "adminTokenHeaders",
            "setAnnouncementStatus",
            "setServiceRestartStatus",
            "loadStoredAdminToken",
            "persistAdminToken",
        ):
            self.assertIn(f"function {function_name}(", js)
        self.assertIn('apiJson("/api/console/announcements"', js)
        self.assertIn('apiJson("/api/console/announcements/preview"', js)
        self.assertIn('apiJson("/api/console/service/restart"', js)
        self.assertIn('"X-SmartLab-Admin-Token"', js)
        self.assertIn("localStorage", js)
        self.assertIn("SMARTLAB_ADMIN_TOKEN_STORAGE_KEY", js)
        self.assertIn("escapeHtml", js)
        self.assertNotIn("sessionStorage", js)

    def test_console_js_apply_queue_posts_remembered_token_header(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.disabled = false;
    this.dataset = {{}};
    this.attributes = {{}};
    this.classList = {{ contains: () => true, toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this.attributes[name] = String(value); }}
  getAttribute(name) {{ return this.attributes[name]; }}
  removeAttribute(name) {{ delete this.attributes[name]; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const calls = [];
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  localStorage: {{
    getItem() {{ return null; }},
    setItem() {{}},
    removeItem() {{}}
  }},
  sessionStorage: new Proxy({{}}, {{
    get() {{ throw new Error("sessionStorage must not be used"); }},
    set() {{ throw new Error("sessionStorage must not be used"); }}
  }}),
  fetch: async (path, options = {{}}) => {{
    calls.push({{ path, headers: options.headers || {{}}, body: options.body || null }});
    if (path === "/api/console/faces/annotations/apply") {{
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{
          ok: true,
          results: [{{ event_id: "evt1", action: "keep_unknown", status: "applied" }}]
        }})
      }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  element("#adminToken").value = "face-token";
  vm.runInContext('state.queue = [{{ event_id: "evt1", action: "keep_unknown" }}]', context);
  await context.applyQueue();
  process.stdout.write(JSON.stringify({{
    calls,
    queue: vm.runInContext("state.queue", context)
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        apply_call = next(
            call for call in payload["calls"] if call["path"] == "/api/console/faces/annotations/apply"
        )
        self.assertEqual(apply_call["path"], "/api/console/faces/annotations/apply")
        self.assertEqual(apply_call["headers"]["X-SmartLab-Admin-Token"], "face-token")
        self.assertEqual(json.loads(apply_call["body"]), {"items": [{"event_id": "evt1", "action": "keep_unknown"}]})
        self.assertEqual(payload["queue"], [])

    def test_console_js_remembers_admin_token_in_local_storage(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.value = "";
    this.listeners = {{}};
    this.classList = {{ contains: () => false, toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener(type, listener) {{ this.listeners[type] = listener; }}
  setAttribute() {{}}
  removeAttribute() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const store = {{ "smartlab.adminToken": "remembered-token" }};
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  FormData: class {{}},
  localStorage: {{
    getItem(key) {{ return Object.prototype.hasOwnProperty.call(store, key) ? store[key] : null; }},
    setItem(key, value) {{ store[key] = String(value); }},
    removeItem(key) {{ delete store[key]; }}
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }},
  fetch: async () => {{ throw new Error("fetch should not be called"); }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

context.loadStoredAdminToken();
const input = element("#adminToken");
const loaded = input.value;
input.value = "new-token";
context.persistAdminToken();
const saved = store["smartlab.adminToken"];
input.value = "";
context.persistAdminToken();
process.stdout.write(JSON.stringify({{
  loaded,
  saved,
  hasToken: Object.prototype.hasOwnProperty.call(store, "smartlab.adminToken")
}}));
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(payload["loaded"], "remembered-token")
        self.assertEqual(payload["saved"], "new-token")
        self.assertFalse(payload["hasToken"])

    def test_console_js_renders_announcement_overrides_with_escaping_and_clear_controls(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.value = "";
    this.checked = false;
    this.className = "";
    this.hidden = false;
    this.dataset = {{}};
    this.listeners = {{}};
    this.classList = {{ toggle() {{}}, remove() {{}}, add() {{}}, contains() {{ return false; }} }};
  }}
  addEventListener(type, listener) {{ this.listeners[type] = listener; }}
  setAttribute(name, value) {{ this[name] = String(value); }}
  removeAttribute(name) {{ delete this[name]; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  confirm: () => true,
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

vm.runInContext(`
state.people = [
  {{ name: "Alice <Admin>", sample_count: 2 }},
  {{ name: "Bob", greeting: "Hi Bob" }},
  {{ name: "Eve \\\\"Q&A\\\\" <Lead's>", greeting: "Hi Eve" }}
];
renderAnnouncementConfig({{
  default_known_text: "Welcome back",
  stranger_enabled: false,
  stranger_text: "Unknown visitor",
  people: {{
    "Alice <Admin>": {{ enabled: true, text: "Hello <Alice>" }},
    "Bob": {{ enabled: false, text: "Muted" }},
    "Eve \\\\"Q&A\\\\" <Lead's>": {{ enabled: true, text: "Quote \\\\"check\\\\"" }}
  }}
}});
`, context);

process.stdout.write(JSON.stringify({{
  defaultKnownText: element("#defaultKnownText").value,
  strangerEnabled: element("#strangerEnabled").checked,
  strangerText: element("#strangerText").value,
  html: element("#personAnnouncements").innerHTML
}}));
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(payload["defaultKnownText"], "Welcome back")
        self.assertFalse(payload["strangerEnabled"])
        self.assertEqual(payload["strangerText"], "Unknown visitor")
        self.assertIn("Alice &lt;Admin&gt;", payload["html"])
        self.assertIn("Hello &lt;Alice&gt;", payload["html"])
        self.assertIn('data-person-override="Alice &lt;Admin&gt;"', payload["html"])
        self.assertIn('data-person-announcement="Alice &lt;Admin&gt;"', payload["html"])
        self.assertIn('data-clear-person-announcement="Alice &lt;Admin&gt;"', payload["html"])
        self.assertIn('aria-label="启用 Alice &lt;Admin&gt; 专属播报"', payload["html"])
        self.assertIn('aria-label="Alice &lt;Admin&gt; 专属播报文案"', payload["html"])
        self.assertIn('aria-label="清除 Alice &lt;Admin&gt; 专属播报"', payload["html"])
        self.assertIn(
            'aria-label="启用 Eve &quot;Q&amp;A&quot; &lt;Lead&#39;s&gt; 专属播报"',
            payload["html"],
        )
        self.assertIn(
            'aria-label="Eve &quot;Q&amp;A&quot; &lt;Lead&#39;s&gt; 专属播报文案"',
            payload["html"],
        )
        self.assertIn(
            'aria-label="清除 Eve &quot;Q&amp;A&quot; &lt;Lead&#39;s&gt; 专属播报"',
            payload["html"],
        )
        self.assertNotIn("Alice <Admin>", payload["html"])
        self.assertNotIn("Hello <Alice>", payload["html"])

    def test_console_js_save_announcements_posts_payload_and_session_token_header(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.value = "";
    this.checked = false;
    this.className = "";
    this.hidden = false;
    this.dataset = {{}};
    this.listeners = {{}};
    this.classList = {{ toggle() {{}}, remove() {{}}, add() {{}}, contains() {{ return false; }} }};
  }}
  addEventListener(type, listener) {{ this.listeners[type] = listener; }}
  setAttribute(name, value) {{ this[name] = String(value); }}
  removeAttribute(name) {{ delete this[name]; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

element("#defaultKnownText").value = " Welcome ";
element("#strangerEnabled").checked = true;
element("#strangerText").value = " Stranger ";
element("#adminToken").value = "session-secret";

const aliceOverride = new Element("aliceOverride");
aliceOverride.dataset.personOverride = "Alice";
aliceOverride.checked = true;
const aliceInput = new Element("aliceInput");
aliceInput.dataset.personAnnouncement = "Alice";
aliceInput.value = " Hi Alice ";
const bobOverride = new Element("bobOverride");
bobOverride.dataset.personOverride = "Bob";
bobOverride.checked = false;
const bobInput = new Element("bobInput");
bobInput.dataset.personAnnouncement = "Bob";
bobInput.value = " Disabled Bob ";

const fetchCalls = [];
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  confirm: () => true,
  fetch: async (path, options = {{}}) => {{
    fetchCalls.push({{ path, headers: options.headers || {{}}, body: options.body || "" }});
    if (path === "/api/console/announcements") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true, config: {{}} }}) }};
    }}
    if (path === "/api/console/faces/people") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true, people: [] }}) }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: (selector) => {{
      if (selector === "[data-person-announcement]") return [aliceInput, bobInput];
      if (selector === "[data-person-override]") return [aliceOverride, bobOverride];
      return [];
    }},
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  await context.saveAnnouncements();
  process.stdout.write(JSON.stringify(fetchCalls));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        calls = json.loads(result.stdout)
        save_call = calls[0]
        payload = json.loads(save_call["body"])

        self.assertEqual(save_call["path"], "/api/console/announcements")
        self.assertEqual(save_call["headers"]["X-SmartLab-Admin-Token"], "session-secret")
        self.assertEqual(payload["default_known_text"], "Welcome")
        self.assertTrue(payload["stranger_enabled"])
        self.assertEqual(payload["stranger_text"], "Stranger")
        self.assertEqual(payload["people"], {"Alice": {"enabled": True, "text": "Hi Alice"}})

    def test_console_js_restart_service_uses_payload_header_and_status_without_token_leak(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.className = "";
    this.hidden = false;
    this.dataset = {{}};
    this.listeners = {{}};
    this.classList = {{ toggle() {{}}, remove() {{}}, add() {{}}, contains() {{ return false; }} }};
  }}
  addEventListener(type, listener) {{ this.listeners[type] = listener; }}
  setAttribute(name, value) {{ this[name] = String(value); }}
  removeAttribute(name) {{ delete this[name]; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

element("#adminToken").value = "do-not-print";
const calls = [];
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  confirm: () => true,
  fetch: async (path, options = {{}}) => {{
    calls.push({{ path, headers: options.headers || {{}}, body: options.body || "" }});
    if (path === "/api/console/service/restart") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true, code: "scheduled" }}) }};
    }}
    if (path === "/api/console/health") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true, orange_pi: {{}}, face: {{}}, homeassistant: {{}} }}) }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  await context.restartService("face");
  process.stdout.write(JSON.stringify({{
    calls,
    statusText: element("#serviceRestartStatus").textContent
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)
        restart_call = payload["calls"][0]

        self.assertEqual(restart_call["path"], "/api/console/service/restart")
        self.assertEqual(restart_call["headers"]["X-SmartLab-Admin-Token"], "do-not-print")
        self.assertEqual(json.loads(restart_call["body"]), {"service": "face"})
        self.assertNotIn("do-not-print", payload["statusText"])

    def test_console_js_renders_device_summary_from_health_payload(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.value = "";
    this.checked = false;
    this.className = "";
    this.hidden = false;
    this.dataset = {{}};
    this.classList = {{ toggle() {{}}, remove() {{}}, add() {{}}, contains() {{ return false; }} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = String(value); }}
  removeAttribute(name) {{ delete this[name]; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  confirm: () => true,
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

vm.runInContext(`
renderDeviceSummary({{
  orange_pi: {{ status: "ok", ip: "192.168.50.55", uptime: "up 4 hours" }},
  face: {{
    status: "degraded",
    api_base: "http://192.168.50.50:5000",
    camera_device: "/dev/video52",
    camera_status: "connected",
    camera_fps: 5,
    detector: {{ backend: "<opencv>" }},
    recognizer_backend: "<sface>"
  }},
  homeassistant: {{ status: "ok" }}
}});
`, context);

process.stdout.write(JSON.stringify({{
  networkHtml: element("#networkSummary").innerHTML,
  cameraHtml: element("#cameraSummary").innerHTML
}}));
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertIn("192.168.50.55", payload["networkHtml"])
        self.assertIn("ok", payload["networkHtml"])
        self.assertIn("5 FPS", payload["cameraHtml"])
        self.assertIn("connected", payload["cameraHtml"])
        self.assertIn("/dev/video52", payload["cameraHtml"])
        self.assertIn("192.168.50.50", payload["cameraHtml"])
        self.assertIn("&lt;opencv&gt;", payload["cameraHtml"])
        self.assertIn("&lt;sface&gt;", payload["cameraHtml"])

    def test_handler_routes_singular_service_restart_payload(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="secret-token")
        original_restart = self.mod.restart_console_service
        self.mod.restart_console_service = (
            lambda name: calls.append(name) or {"ok": True, "code": "ok"}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/service/restart",
                body=json.dumps({"service": "face"}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-SmartLab-Admin-Token": "secret-token",
                },
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.restart_console_service = original_restart

        self.assertEqual(response["status"], 200)
        self.assertEqual(calls, ["face"])

    def test_console_js_face_filter_updates_aria_pressed(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.dataset = {{}};
    this.attributes = {{}};
    this.listeners = {{}};
    this._active = false;
    this.classList = {{
      contains: (name) => name === "active" && this._active,
      toggle: (name, value) => {{
        if (name === "active") this._active = Boolean(value);
      }},
      remove() {{}},
      add: (name) => {{
        if (name === "active") this._active = true;
      }}
    }};
  }}
  addEventListener(type, listener) {{ this.listeners[type] = listener; }}
  setAttribute(name, value) {{ this.attributes[name] = String(value); }}
  getAttribute(name) {{ return this.attributes[name]; }}
  focus() {{}}
  closest(selector) {{ return selector === "[data-status]" ? this : null; }}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const unknown = new Element("unknown");
unknown.dataset.status = "unknown";
unknown._active = true;
const ignored = new Element("ignored");
ignored.dataset.status = "ignored";
const filters = element("#faceFilters");

const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path) => {{
    if (path === "/api/console/faces/events?status=ignored&limit=50") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true, events: [] }}) }};
    }}
    if (path === "/api/console/faces/people") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true, people: [] }}) }};
    }}
    if (path === "/api/console/health") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true }}) }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: (selector) => {{
      if (selector === "#faceFilters [data-status]") return [unknown, ignored];
      if (selector === ".nav-tabs [data-tab]" || selector === ".page" || selector === "[data-action]") return [];
      return [];
    }},
    addEventListener: (type, listener) => {{
      if (type === "DOMContentLoaded") listener();
    }}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);
filters.listeners.click({{ target: ignored }});
setTimeout(() => {{
  process.stdout.write(JSON.stringify({{
    unknownPressed: unknown.getAttribute("aria-pressed"),
    ignoredPressed: ignored.getAttribute("aria-pressed"),
    unknownActive: unknown.classList.contains("active"),
    ignoredActive: ignored.classList.contains("active")
  }}));
}}, 0);
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(payload["unknownPressed"], "false")
        self.assertEqual(payload["ignoredPressed"], "true")
        self.assertFalse(payload["unknownActive"])
        self.assertTrue(payload["ignoredActive"])

    def test_console_js_can_remove_pending_annotation_item(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.dataset = {{}};
    this.classList = {{ toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = value; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

vm.runInContext(`
state.queue = [
  {{ event_id: "evt-1", action: "keep_unknown" }},
  {{ event_id: "evt-2", action: "delete_event" }}
];
renderQueue();
removeQueuedAnnotation(0);
`, context);

process.stdout.write(JSON.stringify({{
  queue: vm.runInContext("state.queue", context),
  queueHtml: element("#annotationQueue").innerHTML
}}));
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(payload["queue"], [{"event_id": "evt-2", "action": "delete_event"}])
        self.assertIn('data-remove-queue-item="0"', payload["queueHtml"])
        self.assertIn("aria-label=", payload["queueHtml"])
        self.assertNotIn("evt-1", payload["queueHtml"])
        self.assertIn("evt-2", payload["queueHtml"])

    def test_console_js_rejects_unsupported_annotation_action(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.dataset = {{}};
    this.classList = {{ toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = value; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

vm.runInContext(`
state.events = [{{ event_id: "evt-1", status: "unknown" }}];
state.selectedEventId = "evt-1";
queueAnnotation("merge_person");
`, context);

process.stdout.write(JSON.stringify({{
  queue: vm.runInContext("state.queue", context),
  queueText: element("#annotationQueue").textContent,
  queueClass: element("#annotationQueue").className
}}));
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(payload["queue"], [])
        self.assertIn("Unsupported annotation action", payload["queueText"])
        self.assertEqual(payload["queueClass"], "empty-state")

    def test_console_js_queues_and_applies_false_positive_without_person(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.disabled = false;
    this.dataset = {{}};
    this.attributes = {{}};
    this.classList = {{ contains: () => true, toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this.attributes[name] = String(value); }}
  getAttribute(name) {{ return this.attributes[name]; }}
  removeAttribute(name) {{ delete this.attributes[name]; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

let applyBody = null;
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path, options = {{}}) => {{
    if (path === "/api/console/faces/annotations/apply") {{
      applyBody = options.body;
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{
          ok: true,
          results: [{{ event_id: "evt-false", action: "mark_false_positive", status: "applied" }}]
        }})
      }};
    }}
    if (path.startsWith("/api/console/faces/events")) {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ events: [] }}) }};
    }}
    if (path === "/api/console/faces/people") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ people: [] }}) }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  vm.runInContext('state.events = [{{ event_id: "evt-false", status: "unknown" }}]; state.selectedEventId = "evt-false";', context);
  context.queueAnnotation("mark_false_positive");
  const queued = vm.runInContext("state.queue.slice()", context);
  await context.applyQueue();
  process.stdout.write(JSON.stringify({{
    queued,
    applyPayload: JSON.parse(applyBody),
    queue: vm.runInContext("state.queue", context)
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        expected_item = {"event_id": "evt-false", "action": "mark_false_positive"}
        self.assertEqual(payload["queued"], [expected_item])
        self.assertEqual(payload["applyPayload"], {"items": [expected_item]})
        self.assertEqual(payload["queue"], [])

    def test_console_js_faces_queue_partial_failures_and_escapes_values(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.hidden = false;
    this.dataset = {{}};
    this.tabIndex = 0;
    this.children = [];
    this.classList = {{ toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = value; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const filterButton = new Element("filter");
filterButton.dataset.status = "unknown";
filterButton.classList = {{
  contains: () => true,
  toggle() {{}},
  remove() {{}},
  add() {{}}
}};

const actionButtons = ["assign_existing", "reassign", "create_person", "keep_unknown", "delete_event"].map((action) => {{
  const button = new Element(action);
  button.dataset.action = action;
  return button;
}});

const fetchCalls = [];
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path, options = {{}}) => {{
    fetchCalls.push([path, options.body || null]);
    if (path === "/api/console/faces/events?status=unknown&limit=50") {{
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{
          ok: true,
          events: [
            {{
              event_id: "evt 1/<x>",
              status: "unknown",
              person: "<script>bad</script>",
              timestamp: "2026-05-29T10:00:00Z",
              confidence: 0.92
            }}
          ]
        }})
      }};
    }}
    if (path === "/api/console/faces/people") {{
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{
          ok: true,
          people: [
            {{ id: "p1", name: "Alice <Admin>" }}
          ]
        }})
      }};
    }}
    if (path === "/api/console/faces/annotations/apply") {{
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{
          ok: false,
          results: [
            {{ event_id: "evt 1/<x>", action: "keep_unknown", status: "applied" }},
            {{ event_id: "missing", action: "delete_event", status: "failed", error: "cannot delete protected event" }}
          ]
        }})
      }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: (selector) => {{
      if (selector === "#faceFilters [data-status]") return [filterButton];
      if (selector === "[data-action]") return actionButtons;
      return [];
    }},
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  await context.refreshFaces();
  context.selectFaceEvent("evt 1/<x>");
  context.queueAnnotation("keep_unknown");
  vm.runInContext('state.queue.push({{ event_id: "missing", action: "delete_event" }})', context);
  await context.applyQueue();
  process.stdout.write(JSON.stringify({{
    calls: fetchCalls,
    eventsHtml: element("#faceEvents").innerHTML,
    peopleHtml: element("#existingPerson").innerHTML,
    previewHtml: element("#facePreview").innerHTML,
    queue: vm.runInContext("state.queue", context),
    queueHtml: element("#annotationQueue").innerHTML,
    queueText: element("#annotationQueue").textContent
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertIn(["/api/console/faces/events?status=unknown&limit=50", None], payload["calls"])
        self.assertIn(["/api/console/faces/people", None], payload["calls"])
        self.assertIn("&lt;script&gt;bad&lt;/script&gt;", payload["eventsHtml"])
        self.assertIn("Alice &lt;Admin&gt;", payload["peopleHtml"])
        self.assertIn("/api/console/faces/events/evt%201%2F%3Cx%3E/thumb", payload["eventsHtml"])
        self.assertIn("/api/console/faces/events/evt%201%2F%3Cx%3E/image", payload["previewHtml"])
        self.assertEqual(payload["queue"], [{"event_id": "missing", "action": "delete_event"}])
        self.assertIn("cannot delete protected event", payload["queueHtml"] + payload["queueText"])

    def test_console_js_refresh_clears_stale_face_preview(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.dataset = {{}};
    this.classList = {{ contains: () => true, toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = value; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

let eventLoads = 0;
const filterButton = new Element("filter");
filterButton.dataset.status = "unknown";
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path) => {{
    if (path === "/api/console/faces/events?status=unknown&limit=50") {{
      eventLoads += 1;
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{
          ok: true,
          events: eventLoads === 1
            ? [{{ event_id: "old-event", status: "unknown", person: "Old Person" }}]
            : [{{ event_id: "new-event", status: "unknown", person: "New Person" }}]
        }})
      }};
    }}
    if (path === "/api/console/faces/people") {{
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{ ok: true, people: [] }})
      }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: (selector) => selector === "#faceFilters [data-status]" ? [filterButton] : [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  await context.refreshFaces();
  context.selectFaceEvent("old-event");
  const staleHtml = element("#facePreview").innerHTML;
  await context.refreshFaces();
  process.stdout.write(JSON.stringify({{
    selectedEventId: vm.runInContext("state.selectedEventId", context),
    previewClass: element("#facePreview").className,
    previewText: element("#facePreview").textContent,
    staleHtml
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertIsNone(payload["selectedEventId"])
        self.assertEqual(payload["previewClass"], "face-preview empty-state")
        self.assertTrue(payload["previewText"])
        self.assertIn("old-event", payload["staleHtml"])

    def test_console_js_refresh_updates_selected_face_preview_metadata(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.dataset = {{}};
    this.classList = {{ contains: () => true, toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = value; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

let eventLoads = 0;
const filterButton = new Element("filter");
filterButton.dataset.status = "unknown";
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path) => {{
    if (path === "/api/console/faces/events?status=unknown&limit=50") {{
      eventLoads += 1;
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{
          ok: true,
          events: eventLoads === 1
            ? [{{ event_id: "same-event", status: "unknown", person: "Old Person" }}]
            : [{{ event_id: "same-event", status: "known", person: "New Person" }}]
        }})
      }};
    }}
    if (path === "/api/console/faces/people") {{
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{ ok: true, people: [] }})
      }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: (selector) => selector === "#faceFilters [data-status]" ? [filterButton] : [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  await context.refreshFaces();
  context.selectFaceEvent("same-event");
  const beforeHtml = element("#facePreview").innerHTML;
  await context.refreshFaces();
  process.stdout.write(JSON.stringify({{
    selectedEventId: vm.runInContext("state.selectedEventId", context),
    beforeHtml,
    afterHtml: element("#facePreview").innerHTML
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(payload["selectedEventId"], "same-event")
        self.assertIn("Old Person", payload["beforeHtml"])
        self.assertIn("New Person", payload["afterHtml"])
        self.assertNotIn("Old Person", payload["afterHtml"])

    def test_console_js_event_rows_update_aria_pressed_selection(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.dataset = {{}};
    this.attributes = {{}};
    this.classList = {{
      toggle: (name, value) => {{
        if (name === "active") this.active = Boolean(value);
      }},
      remove() {{}},
      add() {{}},
      contains: () => false
    }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this.attributes[name] = String(value); }}
  getAttribute(name) {{ return this.attributes[name]; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const rowOne = new Element("row-one");
rowOne.dataset.eventId = "evt-1";
const rowTwo = new Element("row-two");
rowTwo.dataset.eventId = "evt-2";
const rows = [rowOne, rowTwo];
element("#faceEvents").querySelectorAll = (selector) => selector === ".event-row" ? rows : [];
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  document: {{
    querySelector: element,
    querySelectorAll: (selector) => selector === ".event-row" ? rows : [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);
vm.runInContext('state.events = [{{ event_id: "evt-1", status: "unknown" }}, {{ event_id: "evt-2", status: "unknown" }}]; state.selectedEventId = "evt-2"; renderEvents();', context);
context.selectFaceEvent("evt-2");

process.stdout.write(JSON.stringify({{
  renderedHtml: element("#faceEvents").innerHTML,
  rowOnePressed: rowOne.getAttribute("aria-pressed") || null,
  rowTwoPressed: rowTwo.getAttribute("aria-pressed") || null,
  rowOneActive: rowOne.active || false,
  rowTwoActive: rowTwo.active || false
}}));
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertIn('data-event-id="evt-1" aria-pressed="false"', payload["renderedHtml"])
        self.assertIn('data-event-id="evt-2" aria-pressed="true"', payload["renderedHtml"])
        self.assertEqual(payload["rowOnePressed"], "false")
        self.assertEqual(payload["rowTwoPressed"], "true")
        self.assertFalse(payload["rowOneActive"])
        self.assertTrue(payload["rowTwoActive"])

    def test_console_js_apply_queue_ignores_concurrent_submissions(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.disabled = false;
    this.dataset = {{}};
    this.attributes = {{}};
    this.classList = {{ contains: () => true, toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this.attributes[name] = String(value); }}
  getAttribute(name) {{ return this.attributes[name]; }}
  removeAttribute(name) {{ delete this.attributes[name]; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const applyButton = element("#applyQueue");
const postBodies = [];
let releaseApply;
const applyReleased = new Promise((resolve) => {{ releaseApply = resolve; }});
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path, options = {{}}) => {{
    if (path === "/api/console/faces/annotations/apply") {{
      postBodies.push(options.body);
      await applyReleased;
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{
          ok: true,
          results: [{{ event_id: "evt1", action: "keep_unknown", status: "applied" }}]
        }})
      }};
    }}
    if (path === "/api/console/faces/events?status=unknown&limit=50" || path === "/api/console/faces/people") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true, events: [], people: [] }}) }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  vm.runInContext('state.queue = [{{ event_id: "evt1", action: "keep_unknown" }}]', context);
  const first = context.applyQueue();
  const second = context.applyQueue();
  const busySnapshot = {{
    disabled: applyButton.disabled,
    ariaBusy: applyButton.getAttribute("aria-busy")
  }};
  vm.runInContext('state.queue.push({{ event_id: "late", action: "delete_event" }})', context);
  releaseApply();
  await Promise.all([first, second]);
  process.stdout.write(JSON.stringify({{
    postBodies,
    queue: vm.runInContext("state.queue", context),
    busySnapshot,
    disabledAfter: applyButton.disabled,
    ariaBusyAfter: applyButton.getAttribute("aria-busy")
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(len(payload["postBodies"]), 1)
        self.assertEqual(
            json.loads(payload["postBodies"][0]),
            {"items": [{"event_id": "evt1", "action": "keep_unknown"}]},
        )
        self.assertEqual(payload["queue"], [{"event_id": "late", "action": "delete_event"}])
        self.assertTrue(payload["busySnapshot"]["disabled"])
        self.assertEqual(payload["busySnapshot"]["ariaBusy"], "true")
        self.assertFalse(payload["disabledAfter"])
        self.assertIsNone(payload.get("ariaBusyAfter"))

    def test_console_js_apply_keeps_late_queue_item_after_network_failure(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.disabled = false;
    this.dataset = {{}};
    this.attributes = {{}};
    this.classList = {{ contains: () => true, toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this.attributes[name] = String(value); }}
  getAttribute(name) {{ return this.attributes[name]; }}
  removeAttribute(name) {{ delete this.attributes[name]; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

let releaseApply;
const applyReleased = new Promise((resolve) => {{ releaseApply = resolve; }});
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path) => {{
    if (path === "/api/console/faces/annotations/apply") {{
      await applyReleased;
      throw new Error("network down");
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  vm.runInContext('state.queue = [{{ event_id: "evt1", action: "keep_unknown" }}]', context);
  const apply = context.applyQueue();
  vm.runInContext('state.queue.push({{ event_id: "late", action: "delete_event" }})', context);
  releaseApply();
  await apply;
  process.stdout.write(JSON.stringify({{
    queue: vm.runInContext("state.queue", context),
    queueHtml: element("#annotationQueue").innerHTML,
    queueText: element("#annotationQueue").textContent,
    disabledAfter: element("#applyQueue").disabled,
    ariaBusyAfter: element("#applyQueue").getAttribute("aria-busy")
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(
            payload["queue"],
            [
                {"event_id": "evt1", "action": "keep_unknown"},
                {"event_id": "late", "action": "delete_event"},
            ],
        )
        self.assertIn("network down", payload["queueHtml"] + payload["queueText"])
        self.assertFalse(payload["disabledAfter"])
        self.assertIsNone(payload.get("ariaBusyAfter"))

    def test_console_js_apply_reports_degraded_payload_without_results(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.dataset = {{}};
    this.classList = {{ contains: () => true, toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = value; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path) => {{
    if (path === "/api/console/faces/annotations/apply") {{
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{ ok: false, error: "backend refused batch" }})
      }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  vm.runInContext('state.queue.push({{ event_id: "evt1", action: "keep_unknown" }})', context);
  await context.applyQueue();
  process.stdout.write(JSON.stringify({{
    queue: vm.runInContext("state.queue", context),
    queueHtml: element("#annotationQueue").innerHTML,
    queueText: element("#annotationQueue").textContent
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(payload["queue"], [{"event_id": "evt1", "action": "keep_unknown"}])
        self.assertIn("backend refused batch", payload["queueHtml"] + payload["queueText"])

    def test_console_js_apply_uses_readable_fallback_for_empty_degraded_payload(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.dataset = {{}};
    this.classList = {{ contains: () => true, toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = value; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path) => {{
    if (path === "/api/console/faces/annotations/apply") {{
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{ ok: false }})
      }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  vm.runInContext('state.queue.push({{ event_id: "evt1", action: "keep_unknown" }})', context);
  await context.applyQueue();
  process.stdout.write(JSON.stringify({{
    queue: vm.runInContext("state.queue", context),
    queueHtml: element("#annotationQueue").innerHTML,
    queueText: element("#annotationQueue").textContent
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)
        rendered = payload["queueHtml"] + payload["queueText"]

        self.assertEqual(payload["queue"], [{"event_id": "evt1", "action": "keep_unknown"}])
        self.assertIn("同步失败：同步失败", rendered)
        self.assertNotIn("鍚屾", rendered)
        self.assertNotIn("閸氬", rendered)

    def test_console_js_existing_person_reassigns_known_events(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.dataset = {{}};
    this.classList = {{ toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = value; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}
element("#existingPerson").value = "person-2";

let applyBody = "";
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path, options = {{}}) => {{
    if (path === "/api/console/faces/annotations/apply") {{
      applyBody = options.body;
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{
          ok: true,
          results: [{{ event_id: "evt-known", action: "reassign", status: "applied" }}]
        }})
      }};
    }}
    if (path === "/api/console/faces/events?status=unknown&limit=50" || path === "/api/console/faces/people") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true, events: [], people: [] }}) }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  vm.runInContext('state.events = [{{ event_id: "evt-known", status: "known", person: "person-1" }}]; state.selectedEventId = "evt-known";', context);
  context.queueAnnotation("assign_existing");
  await context.applyQueue();
  process.stdout.write(applyBody);
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(
            payload,
            {"items": [{"event_id": "evt-known", "action": "reassign", "person": "person-2"}]},
        )

    def test_console_js_explicit_reassign_action_posts_selected_person(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(selector) {{
    this.selector = selector;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.value = "";
    this.dataset = {{}};
    this.classList = {{ toggle() {{}}, remove() {{}}, add() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = value; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}
element("#existingPerson").value = "person-9";

let applyBody = "";
const context = {{
  console,
  Date,
  JSON,
  encodeURIComponent,
  fetch: async (path, options = {{}}) => {{
    if (path === "/api/console/faces/annotations/apply") {{
      applyBody = options.body;
      return {{
        ok: true,
        status: 200,
        text: async () => JSON.stringify({{
          ok: true,
          results: [{{ event_id: "evt-unknown", action: "reassign", status: "applied" }}]
        }})
      }};
    }}
    if (path === "/api/console/faces/events?status=unknown&limit=50" || path === "/api/console/faces/people") {{
      return {{ ok: true, status: 200, text: async () => JSON.stringify({{ ok: true, events: [], people: [] }}) }};
    }}
    throw new Error(`unexpected path ${{path}}`);
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  vm.runInContext('state.events = [{{ event_id: "evt-unknown", status: "unknown" }}]; state.selectedEventId = "evt-unknown";', context);
  context.queueAnnotation("reassign");
  await context.applyQueue();
  process.stdout.write(applyBody);
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertEqual(
            payload,
            {"items": [{"event_id": "evt-unknown", "action": "reassign", "person": "person-9"}]},
        )

    def test_console_js_renders_degraded_payloads_and_escapes_values(self):
        app_js = MODULE_PATH.parents[0] / "static" / "app.js"
        script = f"""
const fs = require("fs");
const vm = require("vm");

class Element {{
  constructor(id) {{
    this.id = id;
    this.textContent = "";
    this.innerHTML = "";
    this.className = "";
    this.hidden = false;
    this.dataset = {{}};
    this.tabIndex = 0;
    this.classList = {{ toggle() {{}} }};
  }}
  addEventListener() {{}}
  setAttribute(name, value) {{ this[name] = value; }}
  focus() {{}}
}}

const elements = new Map();
function element(selector) {{
  if (!elements.has(selector)) {{
    elements.set(selector, new Element(selector));
  }}
  return elements.get(selector);
}}

const context = {{
  console,
  Date,
  JSON,
  fetch: async (path) => {{
    const payloads = {{
      "/api/console/health": {{
        ok: false,
        orange_pi: {{
          status: "ok",
          ip: "192.168.1.25",
          uptime: "up 3 hours"
        }},
        homeassistant: {{
          status: "down",
          url: "http://ha.local:8123"
        }},
        face: {{
          status: "degraded",
          known_people: 2,
          known_samples: 5,
          unknown_events: 7,
          camera_fps: "12",
          detector: {{ backend: "<img src=x onerror=alert(1)>" }}
        }}
      }},
      "/api/console/diagnostics": {{
        ok: false,
        commands: {{
          disk: {{
            ok: false,
            stderr: "disk unavailable"
          }}
        }}
      }}
    }};
    return {{
      ok: true,
      status: 200,
      text: async () => JSON.stringify(payloads[path])
    }};
  }},
  document: {{
    querySelector: element,
    querySelectorAll: () => [],
    addEventListener: () => {{}}
  }}
}};

vm.createContext(context);
vm.runInContext(fs.readFileSync({json.dumps(str(app_js))}, "utf8"), context);

(async () => {{
  await context.refreshHealth();
  await context.refreshDiagnostics();
  context.fetch = async () => ({{
    ok: true,
    status: 200,
    text: async () => JSON.stringify({{ ok: false, error: "action failed" }})
  }});
  let defaultNotOkRejected = false;
  try {{
    await context.apiJson("/api/console/action");
  }} catch (_error) {{
    defaultNotOkRejected = true;
  }}
  context.fetch = async () => ({{
    ok: true,
    status: 200,
    text: async () => "not json"
  }});
  let invalidJsonRejected = false;
  try {{
    await context.apiJson("/api/console/health", {{}}, true);
  }} catch (_error) {{
    invalidJsonRejected = true;
  }}
  process.stdout.write(JSON.stringify({{
    overviewHtml: element("#overviewGrid").innerHTML,
    diagnosticsText: element("#diagnosticsOutput").textContent,
    statusClass: element("#connectionStatus").className,
    lastRefresh: element("#lastRefresh").textContent,
    defaultNotOkRejected,
    invalidJsonRejected
  }}));
}})().catch((error) => {{
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
}});
"""
        result = subprocess.run(
            ["node", "-e", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            text=True,
        )
        payload = json.loads(result.stdout)

        self.assertIn("192.168.1.25", payload["overviewHtml"])
        self.assertIn("up 3 hours", payload["overviewHtml"])
        self.assertIn("disk unavailable", payload["diagnosticsText"])
        self.assertIn("badge-warning", payload["statusClass"])
        self.assertNotIn("<img src=x onerror=alert(1)>", payload["overviewHtml"])
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", payload["overviewHtml"])
        self.assertTrue(payload["defaultNotOkRejected"])
        self.assertTrue(payload["invalidJsonRejected"])

    def test_app_json_errors_use_http_status_when_payload_is_not_json(self):
        static_dir = MODULE_PATH.parents[0] / "static"
        js = (static_dir / "app.js").read_text(encoding="utf-8")

        self.assertIn("await response.text()", js)
        self.assertIn("JSON.parse", js)
        self.assertIn("请求失败: HTTP", js)
        self.assertIn("payload.error", js)
        self.assertNotIn("await response.json()", js)

    def test_json_response_bytes_are_utf8_single_object(self):
        status, headers, body = self.mod.json_response({"ok": True, "message": "欢迎回来"})

        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(headers["Content-Length"], str(len(body)))
        self.assertIn("欢迎回来".encode("utf-8"), body)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload, {"ok": True, "message": "欢迎回来"})

    def test_error_response_shape_has_ok_false_and_code(self):
        status, headers, body = self.mod.error_response(
            "face api unavailable", code="face_unavailable", status=503
        )

        self.assertEqual(status, 503)
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(headers["Content-Length"], str(len(body)))
        self.assertEqual(
            json.loads(body.decode("utf-8")),
            {"ok": False, "error": "face api unavailable", "code": "face_unavailable"},
        )

    def test_console_config_defaults_to_orange_pi_ports(self):
        config = self.mod.ConsoleConfig()

        self.assertEqual(config.host, "0.0.0.0")
        self.assertEqual(config.port, 8088)
        self.assertEqual(config.face_api_base, "http://127.0.0.1:5000")
        self.assertEqual(config.ha_base, "http://127.0.0.1:8123")
        self.assertEqual(config.static_dir, self.mod.DEFAULT_STATIC_DIR)
        self.assertEqual(config.announcements_path, self.mod.DEFAULT_ANNOUNCEMENTS_PATH)

    def test_config_from_env_applies_overrides(self):
        config = self.mod.config_from_env(
            {
                "SMARTLAB_CONSOLE_HOST": "127.0.0.1",
                "SMARTLAB_CONSOLE_PORT": "9090",
                "SMARTLAB_FACE_API": "http://face.local:5000/",
                "SMARTLAB_HA_BASE": "http://ha.local:8123/",
                "SMARTLAB_ANNOUNCEMENTS_CONFIG": "/tmp/announcements.json",
                "SMARTLAB_CONSOLE_ADMIN_TOKEN": "secret-token",
                "SMARTLAB_MQTT_HOST": "mqtt.local",
                "SMARTLAB_MQTT_PORT": "1884",
                "SMARTLAB_MQTT_TTS_TOPIC": "smartlab/test/tts",
            }
        )

        self.assertEqual(config.host, "127.0.0.1")
        self.assertEqual(config.port, 9090)
        self.assertEqual(config.face_api_base, "http://face.local:5000")
        self.assertEqual(config.ha_base, "http://ha.local:8123")
        self.assertEqual(config.announcements_path, Path("/tmp/announcements.json"))
        self.assertEqual(config.admin_token, "secret-token")
        self.assertEqual(config.mqtt_host, "mqtt.local")
        self.assertEqual(config.mqtt_port, 1884)
        self.assertEqual(config.mqtt_tts_topic, "smartlab/test/tts")

    def test_invalid_env_port_does_not_break_import_and_falls_back(self):
        mod = load_module({"SMARTLAB_CONSOLE_PORT": "not-a-number"})

        config = mod.config_from_env({"SMARTLAB_CONSOLE_PORT": "not-a-number"})

        self.assertEqual(config.port, 8088)

    def test_systemd_unit_exposes_safe_defaults_without_committed_token(self):
        service = (MODULE_PATH.parents[0] / "smartlab-web-console.service").read_text(
            encoding="utf-8"
        )

        self.assertIn("WorkingDirectory=/opt/smartlab-web-console", service)
        self.assertIn(
            "ExecStart=/usr/bin/python3 /opt/smartlab-web-console/smartlab_web_console.py",
            service,
        )
        self.assertIn("Environment=SMARTLAB_CONSOLE_HOST=0.0.0.0", service)
        self.assertIn("Environment=SMARTLAB_CONSOLE_PORT=8088", service)
        self.assertIn("Environment=SMARTLAB_FACE_API=http://127.0.0.1:5000", service)
        self.assertIn("Environment=SMARTLAB_HA_BASE=http://127.0.0.1:8123", service)
        self.assertIn(
            "Environment=SMARTLAB_ANNOUNCEMENTS_CONFIG=/etc/smartlab/announcements.json",
            service,
        )
        self.assertIn("EnvironmentFile=-/etc/smartlab/web-console.env", service)
        self.assertIn("Restart=on-failure", service)
        self.assertIn("NoNewPrivileges=true", service)
        self.assertNotIn("SMARTLAB_CONSOLE_ADMIN_TOKEN=", service)
        self.assertNotIn("secret", service.lower())

    def test_windows_shortcut_helper_defaults_to_orange_pi_console_without_secrets(self):
        script = Path("tools/create_smartlab_web_shortcut.ps1").read_text(
            encoding="utf-8"
        )

        self.assertIn('param(', script)
        self.assertIn('"http://192.168.50.55:8088/"', script)
        self.assertIn('"SmartLab Web Console"', script)
        self.assertIn('"SmartLab 控制台"', script)
        self.assertIn('GetFolderPath("Desktop")', script)
        self.assertIn(".url", script)
        self.assertIn("Set-Content", script)
        self.assertNotIn("SMARTLAB_CONSOLE_ADMIN_TOKEN", script)
        self.assertNotIn("token", script.lower())
        self.assertNotIn("password", script.lower())

    def test_orange_pi_docs_cover_web_console_deployment_and_secret_hygiene(self):
        docs = Path("docs/hardware/orange-pi-face-hub.md").read_text(encoding="utf-8")

        for text in (
            "SmartLab Web Console",
            "/opt/smartlab-web-console",
            "smartlab-web-console.service",
            "/etc/smartlab/web-console.env",
            "SMARTLAB_CONSOLE_ADMIN_TOKEN",
            "http://192.168.50.55:8088/",
            "http://127.0.0.1:8123",
            "http://127.0.0.1:5000",
            "/etc/smartlab/announcements.json",
            "5 FPS",
            "journalctl -u smartlab-web-console",
            "Do not commit face photos, embeddings, cache files, diagnostics exports, or tokens",
        ):
            self.assertIn(text, docs)

    def test_gitignore_covers_local_web_console_artifacts(self):
        ignore = Path(".gitignore").read_text(encoding="utf-8")

        for pattern in (
            "face-review-cache/",
            "*.face-review.json",
            "web-console-cache/",
            "web-console-diagnostics/",
            "smartlab-web-console-*.json",
            "*.web-console.log",
        ):
            self.assertIn(pattern, ignore)

    def test_redact_secrets_masks_password_token_and_authorization(self):
        value = "wifi password=11223344 token abc Authorization: Bearer secret"

        redacted = self.mod.redact_secrets(value)

        self.assertNotIn("11223344", redacted)
        self.assertNotIn("Bearer secret", redacted)
        self.assertIn("password=<redacted>", redacted)
        self.assertIn("Authorization: <redacted>", redacted)

    def test_redact_secrets_masks_json_key_value_secrets(self):
        redacted = self.mod.redact_secrets('{"password":"11223344","token":"abc"}')

        self.assertNotIn("11223344", redacted)
        self.assertNotIn("abc", redacted)
        self.assertIn("<redacted>", redacted)

    def test_redact_secrets_masks_env_style_assignments(self):
        value = "HA_TOKEN=abc psk=11223344 passwd=hunter2 secret=value"

        redacted = self.mod.redact_secrets(value)

        self.assertNotIn("abc", redacted)
        self.assertNotIn("11223344", redacted)
        self.assertNotIn("hunter2", redacted)
        self.assertNotIn("value", redacted)
        self.assertEqual(redacted.count("<redacted>"), 4)

    def test_redact_secrets_masks_cli_flag_values(self):
        value = "--password 11223344 --ha-token abc --secret hidden"

        redacted = self.mod.redact_secrets(value)

        self.assertNotIn("11223344", redacted)
        self.assertNotIn("abc", redacted)
        self.assertNotIn("hidden", redacted)
        self.assertEqual(redacted.count("<redacted>"), 3)

    def test_redact_secrets_masks_cli_equals_flag_values(self):
        value = "--password=11223344 --ha-token=abc --secret=hidden"

        redacted = self.mod.redact_secrets(value)

        self.assertNotIn("11223344", redacted)
        self.assertNotIn("abc", redacted)
        self.assertNotIn("hidden", redacted)
        self.assertIn("--password=<redacted>", redacted)
        self.assertIn("--ha-token=<redacted>", redacted)
        self.assertIn("--secret=<redacted>", redacted)

    def test_redact_secrets_masks_quoted_env_assignment_values(self):
        redacted = self.mod.redact_secrets('PASSWORD="abc def" TOKEN=xyz')

        self.assertNotIn("abc", redacted)
        self.assertNotIn("def", redacted)
        self.assertNotIn("xyz", redacted)
        self.assertIn('PASSWORD="<redacted>"', redacted)
        self.assertIn("TOKEN=<redacted>", redacted)

    def test_redact_secrets_masks_authorization_bearer_string(self):
        redacted = self.mod.redact_secrets("Authorization: Bearer secret")

        self.assertNotIn("Bearer secret", redacted)
        self.assertEqual(redacted, "Authorization: <redacted>")

    def test_fetch_json_returns_payload_and_status(self):
        calls = []

        class FakeResponse:
            headers = {"Content-Type": "application/json"}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"status":"ok"}'

        def fake_urlopen(request, timeout):
            calls.append((request.full_url, timeout))
            return FakeResponse()

        payload = self.mod.fetch_json(
            "http://face/api/health", urlopen=fake_urlopen, timeout=3
        )

        self.assertEqual(payload, {"status": "ok"})
        self.assertEqual(calls, [("http://face/api/health", 3)])

    def test_console_announcement_payload_maps_to_face_api_legacy_shape(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")
        calls = []

        def fake_fetch(url, method="GET", payload=None, timeout=5):
            calls.append((url, method, payload, timeout))
            return {"ok": True, "config": payload or {}}

        result = self.mod.console_save_announcements(
            config,
            {
                "default_known_text": "欢迎回来",
                "stranger_enabled": False,
                "stranger_text": "检测到陌生人",
            },
            fetcher=fake_fetch,
        )

        self.assertTrue(result["ok"])
        self.assertEqual(calls[0][0], "http://face.local:5000/api/faces/announcement-config")
        self.assertEqual(calls[0][1], "POST")
        self.assertEqual(
            calls[0][2],
            {
                "known_spoken_text": "欢迎回来",
                "unknown_spoken_enabled": False,
                "unknown_spoken_text": "检测到陌生人",
                "people": {},
            },
        )

    def test_console_camera_config_proxy_gets_and_sets_rotation(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")
        calls = []

        def fake_fetch(url, method="GET", payload=None, timeout=5):
            calls.append((url, method, payload, timeout))
            return {"ok": True, "rotate": 90, "allowed_rotations": [0, 90, 180, 270]}

        current = self.mod.console_get_camera_config(config, fetcher=fake_fetch)
        changed = self.mod.console_set_camera_config(config, {"rotate": "270"}, fetcher=fake_fetch)

        self.assertEqual(current["rotate"], 90)
        self.assertEqual(changed["rotate"], 90)
        self.assertEqual(
            calls,
            [
                ("http://face.local:5000/api/camera/config", "GET", None, 6),
                ("http://face.local:5000/api/camera/config", "POST", {"rotate": 270}, 10),
            ],
        )

    def test_console_camera_config_proxy_rejects_invalid_rotation_before_post(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")
        calls = []

        with self.assertRaises(ValueError):
            self.mod.console_set_camera_config(
                config,
                {"rotate": 45},
                fetcher=lambda *args, **kwargs: calls.append((args, kwargs)),
            )

        self.assertEqual(calls, [])

    def test_console_announcement_preview_publishes_utf8_tts_message(self):
        calls = []
        config = self.mod.ConsoleConfig(
            mqtt_host="mqtt.local",
            mqtt_port=1884,
            mqtt_tts_topic="smartlab/test/tts",
        )

        def fake_command(parts, **kwargs):
            calls.append((list(parts), kwargs))
            return {"ok": True, "code": "ok", "stdout": "", "stderr": ""}

        result = self.mod.console_preview_announcement(
            config,
            {"spoken_text": "  欢迎回家  "},
            command_runner=fake_command,
        )

        self.assertTrue(result["ok"])
        self.assertTrue(result["preview"])
        self.assertEqual(result["spoken_text"], "欢迎回家")
        self.assertEqual(result["topic"], "smartlab/test/tts")
        self.assertEqual(calls[0][0][:8], [
            "mosquitto_pub",
            "-h",
            "mqtt.local",
            "-p",
            "1884",
            "-t",
            "smartlab/test/tts",
            "-m",
        ])
        message = calls[0][0][8]
        self.assertIn("欢迎回家".encode("utf-8"), message.encode("utf-8"))
        self.assertNotIn("\\u", message)
        self.assertEqual(
            json.loads(message),
            {
                "kind": "announcement_preview",
                "spoken_text": "欢迎回家",
                "message": "欢迎回家",
            },
        )

    def test_console_announcement_preview_rejects_empty_text(self):
        config = self.mod.ConsoleConfig()

        with self.assertRaises(ValueError):
            self.mod.console_preview_announcement(config, {"text": "   "})

    def test_run_command_timeout_is_reported_as_single_object(self):
        def fake_run(*args, **kwargs):
            raise self.mod.subprocess.TimeoutExpired(["systemctl"], 5)

        result = self.mod.run_command(["systemctl"], runner=fake_run, timeout=5)

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "command_timeout")

    def test_build_health_combines_face_ha_and_system_state(self):
        config = self.mod.ConsoleConfig()

        def fake_fetch(url, **kwargs):
            if url.endswith(":5000/api/health"):
                return {
                    "status": "ok",
                    "known_people": 1,
                    "known_samples": 3,
                    "events_total": 7,
                    "unknown_events": 2,
                    "detector": {"backend": "opencv_cascade", "available": True},
                }
            if url.endswith(":8123/api/"):
                return {"message": "API running."}
            raise AssertionError(f"unexpected URL: {url}")

        def fake_command(parts):
            if parts == ["hostname", "-I"]:
                return {"ok": True, "stdout": "192.168.50.55\n", "stderr": ""}
            if parts == ["uptime", "-p"]:
                return {"ok": True, "stdout": "up 2 hours\n", "stderr": ""}
            return {"ok": True, "stdout": "", "stderr": ""}

        health = self.mod.build_health(
            config, fetcher=fake_fetch, command_runner=fake_command
        )

        self.assertTrue(health["ok"])
        self.assertEqual(health["orange_pi"]["ip"], "192.168.50.55")
        self.assertEqual(health["face"]["known_people"], 1)
        self.assertEqual(health["homeassistant"]["status"], "ok")

    def test_build_health_marks_homeassistant_unauthorized_as_reachable_auth_required(self):
        config = self.mod.ConsoleConfig()

        def fake_fetch(url, **kwargs):
            if url.endswith(":5000/api/health"):
                return {"status": "ok"}
            if url.endswith(":8123/api/"):
                raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
            raise AssertionError(f"unexpected URL: {url}")

        def fake_command(parts):
            return {"ok": True, "stdout": "", "stderr": ""}

        health = self.mod.build_health(
            config, fetcher=fake_fetch, command_runner=fake_command
        )

        self.assertTrue(health["ok"])
        self.assertEqual(health["homeassistant"]["status"], "auth_required")
        self.assertTrue(health["homeassistant"]["reachable"])
        self.assertTrue(health["homeassistant"]["auth_required"])
        self.assertEqual(health["homeassistant"]["http_status"], 401)
        self.assertNotIn("homeassistant", health.get("errors", {}))

    def test_build_health_uses_request_host_for_loopback_homeassistant_link(self):
        config = self.mod.ConsoleConfig(ha_base="http://127.0.0.1:8123")

        def fake_fetch(url, **kwargs):
            if url.endswith(":5000/api/health"):
                return {"status": "ok"}
            if url.endswith(":8123/api/"):
                raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
            raise AssertionError(f"unexpected URL: {url}")

        def fake_command(parts):
            return {"ok": True, "stdout": "", "stderr": ""}

        health = self.mod.build_health(
            config,
            fetcher=fake_fetch,
            command_runner=fake_command,
            request_host="192.168.50.55:8088",
        )

        self.assertEqual(health["homeassistant"]["url"], "http://192.168.50.55:8123")
        self.assertEqual(
            health["homeassistant"]["configured_url"],
            "http://127.0.0.1:8123",
        )

    def test_build_health_exposes_face_api_camera_and_recognizer_details(self):
        config = self.mod.ConsoleConfig(face_api_base="http://192.168.50.50:5000")

        def fake_fetch(url, **kwargs):
            if url == "http://192.168.50.50:5000/api/health":
                return {
                    "status": "ok",
                    "camera_device": "/dev/video52",
                    "camera_status": "ok",
                    "recognizer_backend": "opencv_sface",
                    "recognizer_model": "/opt/smartlab-face/models/face_recognition_sface_2021dec.onnx",
                    "quality_gate": {"min_face_width": 56},
                    "detector": {"backend": "opencv_yunet"},
                    "roi": {
                        "enabled": True,
                        "roi_input_size": [360, 480],
                        "last_detection": {"mode": "roi", "source": "recent"},
                    },
                }
            if url.endswith(":8123/api/"):
                return {"message": "API running."}
            raise AssertionError(f"unexpected URL: {url}")

        def fake_command(parts):
            return {"ok": True, "stdout": "", "stderr": ""}

        health = self.mod.build_health(
            config, fetcher=fake_fetch, command_runner=fake_command
        )

        self.assertEqual(health["face"]["api_base"], "http://192.168.50.50:5000")
        self.assertEqual(health["face"]["camera_device"], "/dev/video52")
        self.assertEqual(health["face"]["camera_status"], "ok")
        self.assertEqual(health["face"]["recognizer_backend"], "opencv_sface")
        self.assertEqual(
            health["face"]["recognizer_model"],
            "/opt/smartlab-face/models/face_recognition_sface_2021dec.onnx",
        )
        self.assertEqual(health["face"]["quality_gate"]["min_face_width"], 56)
        self.assertEqual(health["face"]["roi"]["roi_input_size"], [360, 480])
        self.assertEqual(health["face"]["roi"]["last_detection"]["mode"], "roi")

    def test_build_health_degrades_when_face_api_is_down(self):
        config = self.mod.ConsoleConfig()

        def fake_fetch(url, **kwargs):
            if url.endswith(":5000/api/health"):
                raise RuntimeError("connection refused")
            return {"message": "API running."}

        def fake_command(parts):
            return {"ok": False, "stdout": "", "stderr": ""}

        health = self.mod.build_health(
            config, fetcher=fake_fetch, command_runner=fake_command
        )

        self.assertFalse(health["ok"])
        self.assertEqual(health["face"]["status"], "down")
        self.assertEqual(health["face"]["error"], "connection refused")

    def test_build_health_degrades_when_orange_pi_commands_fail(self):
        config = self.mod.ConsoleConfig()

        def fake_fetch(url, **kwargs):
            if url.endswith(":5000/api/health"):
                return {"status": "ok"}
            return {"message": "API running."}

        def fake_command(parts):
            return {
                "ok": False,
                "code": "command_failed",
                "stdout": "",
                "stderr": "permission denied",
            }

        health = self.mod.build_health(
            config, fetcher=fake_fetch, command_runner=fake_command
        )

        self.assertFalse(health["ok"])
        self.assertNotEqual(health["orange_pi"]["status"], "ok")
        self.assertEqual(health["orange_pi"]["commands"]["hostname"]["code"], "command_failed")
        self.assertEqual(health["orange_pi"]["commands"]["uptime"]["stderr"], "permission denied")

    def test_build_health_marks_top_level_not_ok_when_face_is_degraded(self):
        config = self.mod.ConsoleConfig()

        def fake_fetch(url, **kwargs):
            if url.endswith(":5000/api/health"):
                return {"status": "degraded"}
            return {"message": "API running."}

        def fake_command(parts):
            return {"ok": True, "stdout": "", "stderr": ""}

        health = self.mod.build_health(
            config, fetcher=fake_fetch, command_runner=fake_command
        )

        self.assertFalse(health["ok"])
        self.assertEqual(health["face"]["status"], "degraded")

    def test_build_health_redacts_homeassistant_url_userinfo(self):
        config = self.mod.ConsoleConfig(ha_base="http://user:pass@host:8123")

        def fake_fetch(url, **kwargs):
            if url.endswith(":5000/api/health"):
                return {"status": "ok"}
            return {"message": "API running."}

        def fake_command(parts):
            return {"ok": True, "stdout": "", "stderr": ""}

        health = self.mod.build_health(
            config, fetcher=fake_fetch, command_runner=fake_command
        )

        self.assertNotIn("pass", health["homeassistant"]["url"])

    def test_build_health_redacts_homeassistant_url_access_token(self):
        config = self.mod.ConsoleConfig(ha_base="http://host:8123/?access_token=abc")

        def fake_fetch(url, **kwargs):
            if url.endswith(":5000/api/health"):
                return {"status": "ok"}
            return {"message": "API running."}

        def fake_command(parts):
            return {"ok": True, "stdout": "", "stderr": ""}

        health = self.mod.build_health(
            config, fetcher=fake_fetch, command_runner=fake_command
        )

        self.assertNotIn("abc", health["homeassistant"]["url"])

    def test_build_diagnostics_is_not_ok_when_diagnostic_command_fails(self):
        config = self.mod.ConsoleConfig()

        def fake_fetch(url, **kwargs):
            if url.endswith(":5000/api/health"):
                return {"status": "ok"}
            return {"message": "API running."}

        def fake_command(parts, **kwargs):
            if parts == ["df", "-h"]:
                return {
                    "ok": False,
                    "code": "command_failed",
                    "stdout": "",
                    "stderr": "disk unavailable",
                }
            return {"ok": True, "stdout": "", "stderr": ""}

        diagnostics = self.mod.build_diagnostics(
            config, fetcher=fake_fetch, command_runner=fake_command
        )

        self.assertFalse(diagnostics["ok"])
        self.assertFalse(diagnostics["commands"]["disk"]["ok"])

    def test_face_proxy_builds_expected_event_url(self):
        urls = []
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")

        def fake_fetch(url, **kwargs):
            urls.append(url)
            return {"ok": True, "events": [{"event_id": "evt1"}]}

        result = self.mod.console_list_face_events(
            config, status="unknown", limit=20, fetcher=fake_fetch
        )

        self.assertEqual(result["events"][0]["event_id"], "evt1")
        self.assertEqual(
            urls,
            ["http://face.local:5000/api/faces/events?status=unknown&limit=20"],
        )

    def test_face_proxy_apply_annotations_returns_partial_failure_payload(self):
        calls = []
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")

        def fake_fetch(url, method="GET", payload=None, **kwargs):
            calls.append((url, method, payload))
            return {
                "ok": False,
                "results": [
                    {"event_id": "evt1", "status": "applied"},
                    {
                        "event_id": "evt2",
                        "status": "failed",
                        "error": "event not found",
                    },
                ],
            }

        result = self.mod.console_apply_annotations(
            config,
            [{"event_id": "evt1", "action": "keep_unknown"}],
            fetcher=fake_fetch,
        )

        self.assertFalse(result["ok"])
        self.assertEqual(calls[0][0], "http://face.local:5000/api/faces/annotations/apply")
        self.assertEqual(calls[0][1], "POST")
        self.assertEqual(
            calls[0][2],
            {"items": [{"event_id": "evt1", "action": "keep_unknown"}]},
        )

    def test_face_proxy_preview_annotations_posts_expected_payload(self):
        calls = []
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")

        def fake_fetch(url, method="GET", payload=None, **kwargs):
            calls.append((url, method, payload))
            return {"ok": True, "items": [{"event_id": "evt1", "action": "keep_unknown"}]}

        result = self.mod.console_preview_annotations(
            config,
            [{"event_id": "evt1", "action": "keep_unknown"}],
            fetcher=fake_fetch,
        )

        self.assertTrue(result["ok"])
        self.assertEqual(calls[0][0], "http://face.local:5000/api/faces/annotations/preview")
        self.assertEqual(calls[0][1], "POST")
        self.assertEqual(
            calls[0][2],
            {"items": [{"event_id": "evt1", "action": "keep_unknown"}]},
        )

    def test_face_proxy_register_sample_posts_raw_multipart_to_face_api(self):
        calls = []
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")
        body = (
            b"--x\r\n"
            b'Content-Disposition: form-data; name="name"\r\n\r\n'
            b"aidan\r\n"
            b"--x\r\n"
            b'Content-Disposition: form-data; name="image"; filename="face.jpg"\r\n'
            b"Content-Type: image/jpeg\r\n\r\n"
            b"\xff\xd8\xff\r\n"
            b"--x--\r\n"
        )

        class FakeResponse:
            headers = {"Content-Type": "application/json"}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"status":"ok","name":"aidan","faces":1}'

        def fake_urlopen(request, timeout):
            calls.append((request.full_url, request.get_method(), dict(request.header_items()), request.data, timeout))
            return FakeResponse()

        result = self.mod.console_register_face_sample(
            config,
            "multipart/form-data; boundary=x",
            body,
            urlopen=fake_urlopen,
        )

        self.assertEqual(result, {"status": "ok", "name": "aidan", "faces": 1})
        self.assertEqual(calls[0][0], "http://face.local:5000/api/register")
        self.assertEqual(calls[0][1], "POST")
        self.assertEqual(calls[0][3], body)
        self.assertEqual(calls[0][4], 20)
        self.assertEqual(calls[0][2]["Content-type"], "multipart/form-data; boundary=x")

    def test_face_proxy_register_sample_rejects_non_multipart_and_oversized_body(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")

        def fake_urlopen(*args, **kwargs):
            raise AssertionError("invalid upload should not be posted")

        with self.assertRaises(ValueError):
            self.mod.console_register_face_sample(
                config,
                "application/json",
                b"{}",
                urlopen=fake_urlopen,
            )
        with self.assertRaises(ValueError):
            self.mod.console_register_face_sample(
                config,
                "multipart/form-data; boundary=x",
                b"x" * (self.mod.MAX_FACE_UPLOAD_BYTES + 1),
                urlopen=fake_urlopen,
            )

    def test_face_proxy_annotation_items_reject_invalid_inputs(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")
        invalid_items = [
            {"event_id": "evt1", "action": "keep_unknown"},
            "evt1",
            None,
            [object()],
        ]

        def fake_fetch(*args, **kwargs):
            raise AssertionError("invalid annotation items should not be posted")

        for items in invalid_items:
            with self.subTest(items=repr(items)):
                with self.assertRaises(ValueError):
                    self.mod.console_apply_annotations(
                        config, items, fetcher=fake_fetch
                    )
                with self.assertRaises(ValueError):
                    self.mod.console_preview_annotations(
                        config, items, fetcher=fake_fetch
                    )

    def test_face_proxy_annotation_items_reject_invalid_actions_before_post(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")

        def fake_fetch(*args, **kwargs):
            raise AssertionError("invalid annotation action should not be posted")

        with self.assertRaises(ValueError):
            self.mod.console_apply_annotations(
                config,
                [{"event_id": "evt1", "action": "merge_person"}],
                fetcher=fake_fetch,
            )
        with self.assertRaises(ValueError):
            self.mod.console_preview_annotations(
                config,
                [{"event_id": "evt1", "action": "merge_person"}],
                fetcher=fake_fetch,
            )

    def test_face_proxy_annotation_items_reject_missing_event_id_before_post(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")

        def fake_fetch(*args, **kwargs):
            raise AssertionError("missing event_id annotation should not be posted")

        for item in (
            {"action": "keep_unknown"},
            {"event_id": " ", "action": "keep_unknown"},
        ):
            with self.subTest(item=item):
                with self.assertRaises(ValueError):
                    self.mod.console_apply_annotations(config, [item], fetcher=fake_fetch)
                with self.assertRaises(ValueError):
                    self.mod.console_preview_annotations(config, [item], fetcher=fake_fetch)

    def test_face_proxy_annotation_items_reject_missing_reassign_person_before_post(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")

        def fake_fetch(*args, **kwargs):
            raise AssertionError("missing reassign person should not be posted")

        for item in (
            {"event_id": "evt1", "action": "reassign"},
            {"event_id": "evt1", "action": "reassign", "person": " "},
        ):
            with self.subTest(item=item):
                with self.assertRaises(ValueError):
                    self.mod.console_apply_annotations(config, [item], fetcher=fake_fetch)
                with self.assertRaises(ValueError):
                    self.mod.console_preview_annotations(config, [item], fetcher=fake_fetch)

    def test_face_proxy_annotation_items_accept_mapping_elements(self):
        class AnnotationItem(Mapping):
            def __iter__(self):
                return iter(("event_id", "action"))

            def __len__(self):
                return 2

            def __getitem__(self, key):
                return {"event_id": "evt1", "action": "keep_unknown"}[key]

        calls = []
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")

        def fake_fetch(url, method="GET", payload=None, **kwargs):
            calls.append((url, method, payload))
            return {"ok": True}

        self.mod.console_preview_annotations(
            config, (AnnotationItem(),), fetcher=fake_fetch
        )

        self.assertEqual(
            calls[0][2],
            {"items": [{"event_id": "evt1", "action": "keep_unknown"}]},
        )

    def test_face_proxy_annotation_items_accept_delete_reassign_and_false_positive(self):
        calls = []
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")

        def fake_fetch(url, method="GET", payload=None, **kwargs):
            calls.append((url, method, payload))
            return {"ok": True}

        self.mod.console_preview_annotations(
            config,
            [
                {"event_id": "evt1", "action": "delete_event"},
                {"event_id": "evt2", "action": "reassign", "person": "person-1"},
                {"event_id": "evt3", "action": "mark_false_positive"},
            ],
            fetcher=fake_fetch,
        )
        self.mod.console_apply_annotations(
            config,
            [
                {"event_id": "evt1", "action": "delete_event"},
                {"event_id": "evt2", "action": "reassign", "person": "person-1"},
                {"event_id": "evt3", "action": "mark_false_positive"},
            ],
            fetcher=fake_fetch,
        )

        self.assertEqual(len(calls), 2)
        self.assertEqual(
            calls[0][2],
            {
                "items": [
                    {"event_id": "evt1", "action": "delete_event"},
                    {"event_id": "evt2", "action": "reassign", "person": "person-1"},
                    {"event_id": "evt3", "action": "mark_false_positive"},
                ]
            },
        )
        self.assertEqual(
            calls[1][2],
            {
                "items": [
                    {"event_id": "evt1", "action": "delete_event"},
                    {"event_id": "evt2", "action": "reassign", "person": "person-1"},
                    {"event_id": "evt3", "action": "mark_false_positive"},
                ]
            },
        )

    def test_service_restart_rejects_unknown_service(self):
        result = self.mod.restart_console_service(
            "unknown", command_runner=lambda *_a, **_k: {"ok": True}
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "invalid_service")

    def test_service_restart_maps_face_to_systemctl(self):
        calls = []

        def fake_command(parts, **kwargs):
            calls.append(list(parts))
            return {"ok": True, "code": "ok", "stdout": "", "stderr": ""}

        result = self.mod.restart_console_service("face", command_runner=fake_command)

        self.assertTrue(result["ok"])
        self.assertEqual(calls, [["systemctl", "restart", "smartlab-face"]])

    def test_service_restart_schedules_web_console_without_sync_systemctl(self):
        calls = []
        scheduled = []

        def fake_command(parts, **kwargs):
            calls.append(list(parts))
            return {"ok": True, "code": "ok", "stdout": "", "stderr": ""}

        result = self.mod.restart_console_service(
            "web-console",
            command_runner=fake_command,
            scheduler=lambda callback: scheduled.append(callback),
        )

        self.assertEqual(
            result,
            {
                "ok": True,
                "code": "scheduled",
                "scheduled": True,
                "service": "smartlab-web-console",
            },
        )
        self.assertEqual(calls, [])
        self.assertEqual(len(scheduled), 1)

    def test_fetch_bytes_rejects_oversized_body(self):
        oversized_body = b"x" * (self.mod.MAX_IMAGE_BYTES + 1)

        class FakeResponse:
            headers = {"Content-Type": "image/jpeg"}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self, size=-1):
                return oversized_body

        def fake_urlopen(request, timeout):
            return FakeResponse()

        with self.assertRaises(ValueError):
            self.mod.fetch_bytes("http://face/image", urlopen=fake_urlopen)

    def test_handler_routes_health_as_json(self):
        with tempfile.TemporaryDirectory() as static_dir:
            Path(static_dir, "index.html").write_text("<!doctype html>", encoding="utf-8")
            config = self.mod.ConsoleConfig(
                host="127.0.0.1",
                port=0,
                static_dir=Path(static_dir),
            )
            original_build_health = self.mod.build_health
            calls = []

            def fake_build_health(_config, **kwargs):
                calls.append(kwargs.get("request_host"))
                return {"ok": True, "source": "test"}

            self.mod.build_health = fake_build_health
            try:
                response = self._request_from_handler(
                    config,
                    "GET",
                    "/api/console/health",
                    headers={"Host": "192.168.50.55:8088"},
                )
            finally:
                self.mod.build_health = original_build_health

        self.assertEqual(response["status"], 200)
        self.assertEqual(response["content_type"], "application/json; charset=utf-8")
        self.assertEqual(json.loads(response["body"].decode("utf-8")), {"ok": True, "source": "test"})
        self.assertEqual(calls, ["192.168.50.55:8088"])

    def test_handler_static_missing_file_returns_json_404(self):
        with tempfile.TemporaryDirectory() as static_dir:
            config = self.mod.ConsoleConfig(
                host="127.0.0.1",
                port=0,
                static_dir=Path(static_dir),
            )
            response = self._request_from_handler(config, "GET", "/static/app.js")

        self.assertEqual(response["status"], 404)
        self.assertEqual(response["content_type"], "application/json; charset=utf-8")
        self.assertEqual(json.loads(response["body"].decode("utf-8"))["code"], "not_found")

    def test_handler_serves_static_stylesheet_from_static_dir(self):
        with tempfile.TemporaryDirectory() as static_dir:
            Path(static_dir, "styles.css").write_text("body { color: #111; }", encoding="utf-8")
            config = self.mod.ConsoleConfig(
                host="127.0.0.1",
                port=0,
                static_dir=Path(static_dir),
            )
            response = self._request_from_handler(config, "GET", "/static/styles.css")

        self.assertEqual(response["status"], 200)
        self.assertEqual(response["content_type"], "text/css")
        self.assertEqual(response["body"], b"body { color: #111; }")

    def test_handler_rejects_non_loopback_service_restart_without_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="")
        original_restart = self.mod.restart_console_service
        self.mod.restart_console_service = lambda name: calls.append(name) or {"ok": True}
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/services/face/restart",
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.restart_console_service = original_restart

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 403)
        self.assertEqual(payload["code"], "forbidden")
        self.assertEqual(calls, [])

    def test_handler_allows_non_loopback_service_restart_with_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="secret-token")
        original_restart = self.mod.restart_console_service
        self.mod.restart_console_service = lambda name: calls.append(name) or {"ok": True, "code": "ok"}
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/services/face/restart",
                headers={"X-SmartLab-Admin-Token": "secret-token"},
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.restart_console_service = original_restart

        self.assertEqual(response["status"], 200)
        self.assertEqual(calls, ["face"])

    def test_handler_rejects_invalid_json_body(self):
        config = self.mod.ConsoleConfig()

        response = self._request_from_handler(
            config,
            "POST",
            "/api/console/announcements",
            body=b"{",
            headers={"Content-Type": "application/json"},
        )

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 400)
        self.assertEqual(payload["code"], "invalid_input")

    def test_handler_rejects_non_loopback_announcement_save_without_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="")
        original_save = self.mod.console_save_announcements
        self.mod.console_save_announcements = (
            lambda _config, payload: calls.append(payload) or {"ok": True}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/announcements",
                body=json.dumps({"enabled": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.console_save_announcements = original_save

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 403)
        self.assertEqual(payload["code"], "forbidden")
        self.assertNotIn("secret", response["body"].decode("utf-8").lower())
        self.assertEqual(calls, [])

    def test_handler_allows_non_loopback_announcement_save_with_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="secret-token")
        original_save = self.mod.console_save_announcements
        self.mod.console_save_announcements = (
            lambda _config, payload: calls.append(payload) or {"ok": True}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/announcements",
                body=json.dumps({"enabled": True}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-SmartLab-Admin-Token": "secret-token",
                },
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.console_save_announcements = original_save

        self.assertEqual(response["status"], 200)
        self.assertEqual(calls, [{"enabled": True}])

    def test_handler_allows_loopback_announcement_save_without_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="")
        original_save = self.mod.console_save_announcements
        self.mod.console_save_announcements = (
            lambda _config, payload: calls.append(payload) or {"ok": True}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/announcements",
                body=json.dumps({"enabled": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                client_address=("127.0.0.1", 43000),
            )
        finally:
            self.mod.console_save_announcements = original_save

        self.assertEqual(response["status"], 200)
        self.assertEqual(calls, [{"enabled": True}])

    def test_handler_rejects_non_loopback_face_annotations_apply_without_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="")
        original_apply = self.mod.console_apply_annotations
        self.mod.console_apply_annotations = (
            lambda _config, items: calls.append(list(items)) or {"ok": True}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/faces/annotations/apply",
                body=json.dumps({"items": [{"event_id": "evt1", "action": "delete_event"}]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.console_apply_annotations = original_apply

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 403)
        self.assertEqual(payload["code"], "forbidden")
        self.assertEqual(calls, [])

    def test_handler_rejects_non_loopback_face_annotations_apply_malformed_body_without_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="")
        original_apply = self.mod.console_apply_annotations
        self.mod.console_apply_annotations = (
            lambda _config, items: calls.append(list(items)) or {"ok": True}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/faces/annotations/apply",
                body=b"{",
                headers={"Content-Type": "application/json"},
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.console_apply_annotations = original_apply

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 403)
        self.assertEqual(payload["code"], "forbidden")
        self.assertEqual(calls, [])

    def test_handler_allows_non_loopback_face_annotations_apply_with_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="secret-token")
        original_apply = self.mod.console_apply_annotations
        self.mod.console_apply_annotations = (
            lambda _config, items: calls.append(list(items)) or {"ok": True, "results": []}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/faces/annotations/apply",
                body=json.dumps({"items": [{"event_id": "evt1", "action": "keep_unknown"}]}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-SmartLab-Admin-Token": "secret-token",
                },
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.console_apply_annotations = original_apply

        self.assertEqual(response["status"], 200)
        self.assertEqual(calls, [[{"event_id": "evt1", "action": "keep_unknown"}]])

    def test_handler_allows_loopback_face_annotations_apply_without_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="")
        original_apply = self.mod.console_apply_annotations
        self.mod.console_apply_annotations = (
            lambda _config, items: calls.append(list(items)) or {"ok": True, "results": []}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/faces/annotations/apply",
                body=json.dumps({"items": [{"event_id": "evt1", "action": "keep_unknown"}]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                client_address=("127.0.0.1", 43000),
            )
        finally:
            self.mod.console_apply_annotations = original_apply

        self.assertEqual(response["status"], 200)
        self.assertEqual(calls, [[{"event_id": "evt1", "action": "keep_unknown"}]])

    def test_handler_rejects_non_loopback_face_register_without_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="")
        original_register = getattr(self.mod, "console_register_face_sample", None)
        self.mod.console_register_face_sample = (
            lambda _config, content_type, body: calls.append((content_type, body)) or {"ok": True}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/faces/register",
                body=b"--x--\r\n",
                headers={"Content-Type": "multipart/form-data; boundary=x"},
                client_address=("192.0.2.10", 43000),
            )
        finally:
            if original_register is None:
                delattr(self.mod, "console_register_face_sample")
            else:
                self.mod.console_register_face_sample = original_register

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 403)
        self.assertEqual(payload["code"], "forbidden")
        self.assertEqual(calls, [])

    def test_handler_allows_non_loopback_face_register_with_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="secret-token")
        original_register = getattr(self.mod, "console_register_face_sample", None)
        self.mod.console_register_face_sample = (
            lambda _config, content_type, body: calls.append((content_type, body))
            or {"status": "ok", "name": "aidan", "faces": 1}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/faces/register",
                body=b"--x--\r\n",
                headers={
                    "Content-Type": "multipart/form-data; boundary=x",
                    "X-SmartLab-Admin-Token": "secret-token",
                },
                client_address=("192.0.2.10", 43000),
            )
        finally:
            if original_register is None:
                delattr(self.mod, "console_register_face_sample")
            else:
                self.mod.console_register_face_sample = original_register

        self.assertEqual(response["status"], 200)
        self.assertEqual(calls, [("multipart/form-data; boundary=x", b"--x--\r\n")])
        self.assertEqual(json.loads(response["body"].decode("utf-8"))["name"], "aidan")

    def test_handler_routes_announcement_preview_before_save(self):
        calls = []
        config = self.mod.ConsoleConfig()
        original_preview = getattr(self.mod, "console_preview_announcement", None)
        self.mod.console_preview_announcement = (
            lambda _config, payload: calls.append(payload)
            or {"ok": True, "preview": True, "spoken_text": payload["text"]}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/announcements/preview",
                body=json.dumps({"text": "hello"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
        finally:
            if original_preview is None:
                delattr(self.mod, "console_preview_announcement")
            else:
                self.mod.console_preview_announcement = original_preview

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 200)
        self.assertEqual(calls, [{"text": "hello"}])
        self.assertTrue(payload["preview"])

    def test_handler_rejects_non_loopback_announcement_preview_without_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="")
        original_preview = self.mod.console_preview_announcement
        self.mod.console_preview_announcement = (
            lambda _config, payload: calls.append(payload) or {"ok": True}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/announcements/preview",
                body=json.dumps({"text": "hello"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.console_preview_announcement = original_preview

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 403)
        self.assertEqual(payload["code"], "forbidden")
        self.assertEqual(calls, [])

    def test_handler_rejects_non_loopback_announcement_preview_malformed_body_without_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="")
        original_preview = self.mod.console_preview_announcement
        self.mod.console_preview_announcement = (
            lambda _config, payload: calls.append(payload) or {"ok": True}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/announcements/preview",
                body=b"{",
                headers={"Content-Type": "application/json"},
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.console_preview_announcement = original_preview

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 403)
        self.assertEqual(payload["code"], "forbidden")
        self.assertEqual(calls, [])

    def test_handler_allows_non_loopback_announcement_preview_with_token(self):
        calls = []
        config = self.mod.ConsoleConfig(admin_token="secret-token")
        original_preview = self.mod.console_preview_announcement
        self.mod.console_preview_announcement = (
            lambda _config, payload: calls.append(payload)
            or {"ok": True, "preview": True, "spoken_text": payload["text"]}
        )
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/announcements/preview",
                body=json.dumps({"text": "hello"}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-SmartLab-Admin-Token": "secret-token",
                },
                client_address=("192.0.2.10", 43000),
            )
        finally:
            self.mod.console_preview_announcement = original_preview

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 200)
        self.assertEqual(calls, [{"text": "hello"}])
        self.assertTrue(payload["preview"])

    def test_handler_proxy_uses_lowercase_content_type_header(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")
        original_fetch_bytes = self.mod.fetch_bytes
        self.mod.fetch_bytes = lambda *args, **kwargs: (b"image-bytes", {"content-type": "image/jpeg"})
        try:
            response = self._request_from_handler(
                config,
                "GET",
                "/api/console/faces/events/event%201/thumb",
            )
        finally:
            self.mod.fetch_bytes = original_fetch_bytes

        self.assertEqual(response["status"], 200)
        self.assertEqual(response["content_type"], "image/jpeg")
        self.assertEqual(response["body"], b"image-bytes")

    def test_handler_proxies_camera_snapshot_from_face_api(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")
        calls = []

        def fake_fetch_bytes(url, timeout=5, max_bytes=None):
            calls.append((url, timeout, max_bytes))
            return b"snapshot-bytes", {"Content-Type": "image/jpeg"}

        original_fetch_bytes = self.mod.fetch_bytes
        self.mod.fetch_bytes = fake_fetch_bytes
        try:
            response = self._request_from_handler(
                config,
                "GET",
                "/api/console/camera/snapshot",
            )
        finally:
            self.mod.fetch_bytes = original_fetch_bytes

        self.assertEqual(response["status"], 200)
        self.assertEqual(response["content_type"], "image/jpeg")
        self.assertEqual(response["body"], b"snapshot-bytes")
        self.assertEqual(
            calls,
            [("http://face.local:5000/api/snapshot", 10, self.mod.MAX_IMAGE_BYTES)],
        )

    def test_handler_camera_config_get_and_post_proxy_to_face_api(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000", admin_token="")
        calls = []

        original_get = getattr(self.mod, "console_get_camera_config", None)
        original_set = getattr(self.mod, "console_set_camera_config", None)
        self.mod.console_get_camera_config = lambda _config: calls.append(("GET", None)) or {"ok": True, "rotate": 0}
        self.mod.console_set_camera_config = (
            lambda _config, payload: calls.append(("POST", payload)) or {"ok": True, "rotate": 90}
        )
        try:
            get_response = self._request_from_handler(config, "GET", "/api/console/camera/config")
            post_response = self._request_from_handler(
                config,
                "POST",
                "/api/console/camera/config",
                body=json.dumps({"rotate": 90}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                client_address=("192.0.2.10", 43000),
            )
        finally:
            if original_get is None:
                delattr(self.mod, "console_get_camera_config")
            else:
                self.mod.console_get_camera_config = original_get
            if original_set is None:
                delattr(self.mod, "console_set_camera_config")
            else:
                self.mod.console_set_camera_config = original_set

        self.assertEqual(get_response["status"], 200)
        self.assertEqual(post_response["status"], 200)
        self.assertEqual(calls, [("GET", None), ("POST", {"rotate": 90})])

    def test_handler_camera_config_post_requires_configured_admin_token(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000", admin_token="secret")
        calls = []
        original_set = getattr(self.mod, "console_set_camera_config", None)
        self.mod.console_set_camera_config = lambda _config, payload: calls.append(payload) or {"ok": True}
        try:
            response = self._request_from_handler(
                config,
                "POST",
                "/api/console/camera/config",
                body=json.dumps({"rotate": 90}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                client_address=("192.0.2.10", 43000),
            )
        finally:
            if original_set is None:
                delattr(self.mod, "console_set_camera_config")
            else:
                self.mod.console_set_camera_config = original_set

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 403)
        self.assertEqual(payload["code"], "forbidden")
        self.assertEqual(calls, [])

    def test_handler_proxy_reports_oversized_image_as_request_failed(self):
        config = self.mod.ConsoleConfig(face_api_base="http://face.local:5000")
        original_fetch_bytes = self.mod.fetch_bytes
        self.mod.fetch_bytes = lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("response too large"))
        try:
            response = self._request_from_handler(
                config,
                "GET",
                "/api/console/faces/events/event1/image",
            )
        finally:
            self.mod.fetch_bytes = original_fetch_bytes

        payload = json.loads(response["body"].decode("utf-8"))
        self.assertEqual(response["status"], 502)
        self.assertEqual(payload["code"], "request_failed")

    def _request_from_handler(
        self,
        config,
        method,
        path,
        body=None,
        headers=None,
        client_address=None,
    ):
        handler_class = self.mod.make_handler(config)

        class TestServer(self.mod.ThreadingHTTPServer):
            def finish_request(self, request, address):
                handler_class(
                    request,
                    client_address or address,
                    self,
                )

        server = TestServer(("127.0.0.1", 0), handler_class)
        thread = threading.Thread(target=server.serve_forever)
        thread.daemon = True
        thread.start()
        try:
            connection = http.client.HTTPConnection(*server.server_address, timeout=5)
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            body_bytes = response.read()
            return {
                "status": response.status,
                "content_type": response.getheader("Content-Type"),
                "body": body_bytes,
            }
        finally:
            connection.close()
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

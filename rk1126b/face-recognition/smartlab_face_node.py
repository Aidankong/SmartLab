#!/usr/bin/env python3
"""Buildroot-friendly SmartLab face node for RK1126B.

The target image already ships Python, OpenCV, and NumPy, but may not have
Flask or requests. This service keeps runtime dependencies to those three
pieces plus the Python standard library.
"""

import argparse
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import warnings
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore", category=DeprecationWarning)
import cgi

try:
    import cv2
except ImportError:  # Allows unit tests on hosts without OpenCV.
    cv2 = None


LOG = logging.getLogger("smartlab-face-node")
DEFAULT_DATA_DIR = Path(os.environ.get("DATA_DIR", "/opt/smartlab-face/data"))
DEFAULT_MODEL_DIR = Path(os.environ.get("MODEL_DIR", "/opt/smartlab-face/models"))
DEFAULT_FACE_ENV_PATH = Path(os.environ.get("SMARTLAB_FACE_ENV", "/etc/smartlab/face.env"))
SMARTLABCTL = Path(os.environ.get("SMARTLABCTL", "/usr/local/bin/smartlabctl"))
DEFAULT_DETECTOR_THRESHOLD = 0.85
DEFAULT_MIN_FACE_SIZE = 48
DEFAULT_MIN_FACE_ASPECT = 0.45
DEFAULT_MAX_FACE_ASPECT = 2.2
DEFAULT_MIN_BRIGHTNESS = 0.0
DEFAULT_MAX_BRIGHTNESS = 255.0
DEFAULT_MIN_BLUR_SCORE = 0.0
ALLOWED_CAMERA_ROTATIONS = [0, 90, 180, 270]


def parse_camera_device(value):
    text = str(value).strip()
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def parse_rotation(value):
    try:
        degrees = int(str(value).strip() or "0") % 360
    except (TypeError, ValueError) as exc:
        raise ValueError("camera rotation must be one of 0, 90, 180, or 270") from exc
    if degrees not in set(ALLOWED_CAMERA_ROTATIONS):
        raise ValueError("camera rotation must be one of 0, 90, 180, or 270")
    return degrees


def rotate_image(image, degrees):
    degrees = parse_rotation(degrees)
    if degrees == 0:
        return image
    if cv2 is None:
        raise RuntimeError("OpenCV is not available")
    flags = {
        90: cv2.ROTATE_90_CLOCKWISE,
        180: cv2.ROTATE_180,
        270: cv2.ROTATE_90_COUNTERCLOCKWISE,
    }
    return cv2.rotate(image, flags[degrees])


def set_env_value(env_path, key, value):
    path = Path(env_path)
    line = f'{key}="{value}"'
    lines = []
    if path.exists():
        lines = path.read_text(encoding="utf-8").splitlines()

    replaced = False
    output = []
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    for existing in lines:
        if pattern.match(existing):
            output.append(line)
            replaced = True
        else:
            output.append(existing)
    if not replaced:
        output.append(line)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(output) + "\n", encoding="utf-8")


def apply_camera_rotation(camera, rotate):
    degrees = parse_rotation(rotate)
    setter = getattr(camera, "set_rotation", None)
    if callable(setter):
        return parse_rotation(setter(degrees))
    setattr(camera, "rotate", degrees)
    return degrees


def camera_config_payload(camera, env_path=None, persisted=None):
    payload = {
        "ok": True,
        "rotate": parse_rotation(getattr(camera, "rotate", 0)),
        "allowed_rotations": ALLOWED_CAMERA_ROTATIONS,
        "env_path": str(env_path or DEFAULT_FACE_ENV_PATH),
    }
    if persisted is not None:
        payload["persisted"] = bool(persisted)
    return payload


def find_cascade_path(model_dir, env_path=None):
    candidates = []
    if env_path:
        candidates.append(Path(env_path))

    model_dir = Path(model_dir)
    candidates.extend(
        [
            model_dir / "haarcascade_frontalface_default.xml",
            model_dir / "lbpcascade_frontalface.xml",
            Path(__file__).resolve().parent / "models" / "haarcascade_frontalface_default.xml",
            Path("/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml"),
            Path("/usr/share/opencv/haarcascades/haarcascade_frontalface_default.xml"),
            Path("/usr/local/share/opencv4/haarcascades/haarcascade_frontalface_default.xml"),
        ]
    )

    for path in candidates:
        if path and path.exists():
            return path
    return None


def find_model_path(model_dir, env_path, filename):
    if env_path:
        path = Path(env_path)
        if path.exists():
            return path

    path = Path(model_dir) / filename
    if path.exists():
        return path
    return None


def normalize_embedding(embedding):
    vec = np.asarray(embedding, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vec))
    if norm <= 1e-8:
        return vec
    return vec / norm


def cosine_similarity(a, b):
    a = np.asarray(a, dtype=np.float32).reshape(-1)
    b = np.asarray(b, dtype=np.float32).reshape(-1)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-8:
        return -1.0
    return float(np.dot(a, b) / denom)


def safe_name(name):
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", name.strip())
    return cleaned or "person"


def extract_json_object(text):
    """Extract the first complete JSON object from command output."""
    if not text:
        raise ValueError("empty command output")
    start = text.find("{")
    if start < 0:
        raise ValueError("JSON object not found")
    decoder = json.JSONDecoder()
    payload, _end = decoder.raw_decode(text[start:])
    if not isinstance(payload, dict):
        raise ValueError("JSON output must be an object")
    return payload


def run_smartlabctl_json(args, timeout=30):
    command = [str(SMARTLABCTL), *list(args)]
    try:
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return {"ok": False, "error": "smartlabctl not found"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "smartlabctl timed out", "args": list(args)}

    try:
        payload = extract_json_object(completed.stdout)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "error": f"invalid smartlabctl JSON: {exc}",
            "returncode": completed.returncode,
            "stderr": completed.stderr.strip(),
        }
    if completed.returncode != 0 and "ok" not in payload:
        payload["ok"] = False
    return payload


def schedule_smartlabctl(args):
    def worker():
        time.sleep(0.75)
        run_smartlabctl_json(args, timeout=60)

    threading.Thread(target=worker, daemon=True).start()


DEFAULT_ANNOUNCEMENT_CONFIG = {
    "schema_version": 1,
    "known_spoken_text": "欢迎回来",
    "unknown_spoken_enabled": True,
    "unknown_spoken_text": "注意，检测到陌生人进入实验室",
    "people": {},
}


def announcement_config_path():
    return Path(os.environ.get("SMARTLAB_ANNOUNCEMENTS_CONFIG", "/etc/smartlab/announcements.json"))


def parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return bool(value)


class FaceAnnouncementConfig:
    def __init__(self, data_dir, config_path=None):
        self.path = Path(config_path) if config_path else announcement_config_path()
        self.legacy_path = Path(data_dir) / "announcement_config.json"

    def load(self):
        config = dict(DEFAULT_ANNOUNCEMENT_CONFIG)
        paths = [self.path]
        if self.legacy_path != self.path:
            paths.append(self.legacy_path)
        for path in paths:
            if not path.exists():
                continue
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    config.update(loaded)
                    break
            except (OSError, json.JSONDecodeError):
                LOG.warning("Could not read announcement config: %s", path)
        return self.normalize(config)

    def normalize(self, config):
        merged = dict(DEFAULT_ANNOUNCEMENT_CONFIG)
        merged.update(config or {})
        known_text = str(
            merged.get("default_known_text")
            or merged.get("known_spoken_text")
            or DEFAULT_ANNOUNCEMENT_CONFIG["known_spoken_text"]
        ).strip()
        unknown_enabled = parse_bool(
            merged.get("stranger_enabled", merged.get("unknown_spoken_enabled", True))
        )
        unknown_text = str(
            merged.get("stranger_text")
            or merged.get("unknown_spoken_text")
            or DEFAULT_ANNOUNCEMENT_CONFIG["unknown_spoken_text"]
        ).strip()
        people = {}
        raw_people = merged.get("people", {})
        if isinstance(raw_people, dict):
            for name, info in raw_people.items():
                if not isinstance(info, dict):
                    continue
                clean_name = str(name).strip()
                if not clean_name:
                    continue
                people[clean_name] = {
                    "enabled": parse_bool(info.get("enabled", True)),
                    "text": str(info.get("text") or "").strip(),
                }
        return {
            "schema_version": 1,
            "known_spoken_text": known_text,
            "default_known_text": known_text,
            "unknown_spoken_enabled": unknown_enabled,
            "stranger_enabled": unknown_enabled,
            "unknown_spoken_text": unknown_text,
            "stranger_text": unknown_text,
            "people": people,
        }

    def save(self, updates):
        config = self.load()
        for key in (
            "known_spoken_text",
            "default_known_text",
            "unknown_spoken_enabled",
            "stranger_enabled",
            "unknown_spoken_text",
            "stranger_text",
            "people",
        ):
            if key in updates and updates[key] is not None:
                config[key] = updates[key]
        if updates.get("known_spoken_text") is not None:
            config["default_known_text"] = updates["known_spoken_text"]
        if updates.get("default_known_text") is not None:
            config["known_spoken_text"] = updates["default_known_text"]
        if updates.get("unknown_spoken_enabled") is not None:
            config["stranger_enabled"] = updates["unknown_spoken_enabled"]
        if updates.get("stranger_enabled") is not None:
            config["unknown_spoken_enabled"] = updates["stranger_enabled"]
        if updates.get("unknown_spoken_text") is not None:
            config["stranger_text"] = updates["unknown_spoken_text"]
        if updates.get("stranger_text") is not None:
            config["unknown_spoken_text"] = updates["stranger_text"]
        config = self.normalize(config)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new_schema = {
            "schema_version": 1,
            "default_known_text": config["default_known_text"],
            "stranger_enabled": config["stranger_enabled"],
            "stranger_text": config["stranger_text"],
            "people": config["people"],
        }
        temp_path = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex}.tmp")
        try:
            with temp_path.open("w", encoding="utf-8") as f:
                f.write(json.dumps(new_schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, self.path)
        finally:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                LOG.warning("Could not remove temporary announcement config: %s", temp_path)
        return config


def _person_announcement(match, config):
    people = config.get("people", {})
    if not isinstance(people, dict):
        return None
    person = people.get(str(match.get("name") or "").strip())
    if not isinstance(person, dict):
        return None
    if not parse_bool(person.get("enabled", True)):
        return ""
    text = str(person.get("text") or "").strip()
    return text or None


def add_announcement_fields(match, config):
    if match.get("is_known"):
        person_text = _person_announcement(match, config)
        spoken_text = str(
            person_text
            if person_text is not None
            else match.get("greeting") or config.get("known_spoken_text") or DEFAULT_ANNOUNCEMENT_CONFIG["known_spoken_text"]
        ).strip()
        match["kind"] = "face_known"
        match["announce"] = bool(spoken_text)
        match["spoken_text"] = spoken_text
        match["message"] = spoken_text
        return match

    message = str(config.get("unknown_spoken_text") or DEFAULT_ANNOUNCEMENT_CONFIG["unknown_spoken_text"]).strip()
    enabled = parse_bool(config.get("unknown_spoken_enabled", True))
    match["kind"] = "face_unknown"
    match["announce"] = enabled
    match["spoken_text"] = message if enabled else ""
    match["message"] = message
    return match


class FaceStore:
    def __init__(self, data_dir, threshold=0.45):
        self.data_dir = Path(data_dir)
        self.known_dir = self.data_dir / "known_faces"
        self.meta_path = self.known_dir / "faces_meta.json"
        self.threshold = float(threshold)
        self.meta = {"schema_version": 2, "people": {}}
        self.known = {}
        self.load()

    def load(self):
        self.known = {}
        self.meta = {"schema_version": 2, "people": {}}
        if not self.meta_path.exists():
            return

        with self.meta_path.open("r", encoding="utf-8") as f:
            meta = json.load(f)

        if isinstance(meta, dict) and meta.get("schema_version") == 2:
            self.meta = {"schema_version": 2, "people": meta.get("people", {})}
            for name, info in self.meta["people"].items():
                samples = []
                for sample in info.get("samples", []):
                    emb_path = Path(sample.get("embedding_file", ""))
                    if not emb_path.exists():
                        continue
                    loaded = dict(sample)
                    loaded["embedding"] = normalize_embedding(np.load(emb_path))
                    samples.append(loaded)
                if samples:
                    self.known[name] = {
                        "samples": samples,
                        "greeting": info.get("greeting", ""),
                        "updated_at": info.get("updated_at", ""),
                    }
            return

        # Legacy format: {"name": {"embedding_file": "...", "greeting": "..."}}
        people = {}
        for name, info in meta.items():
            emb_path = Path(info.get("embedding_file", ""))
            if not emb_path.exists():
                continue
            sample_id = safe_name(name)
            sample = {
                "sample_id": sample_id,
                "embedding_file": str(emb_path),
                "image_file": info.get("image_file", ""),
                "created_at": info.get("registered_at", ""),
                "embedding": normalize_embedding(np.load(emb_path)),
            }
            people[name] = {
                "display_name": name,
                "greeting": info.get("greeting", ""),
                "samples": [{k: v for k, v in sample.items() if k != "embedding"}],
                "updated_at": info.get("registered_at", ""),
            }
            self.known[name] = {
                "samples": [sample],
                "greeting": info.get("greeting", ""),
                "updated_at": info.get("registered_at", ""),
            }
        self.meta = {"schema_version": 2, "people": people}

    def save_meta(self):
        self.known_dir.mkdir(parents=True, exist_ok=True)
        with self.meta_path.open("w", encoding="utf-8") as f:
            json.dump(self.meta, f, ensure_ascii=False, indent=2)

    def add(self, name, embedding, greeting=""):
        return self.add_sample(name, embedding, greeting)

    def set_person_greeting(self, name, greeting):
        person_name = str(name).strip()
        if not person_name:
            return {"ok": False, "error": "missing person"}
        people = self.meta.setdefault("people", {})
        if person_name not in people:
            return {"ok": False, "error": "person not found", "person": person_name}
        text = str(greeting or "").strip()
        now = datetime.now().isoformat(timespec="seconds")
        people[person_name]["greeting"] = text
        people[person_name]["updated_at"] = now
        self.save_meta()
        if person_name in self.known:
            self.known[person_name]["greeting"] = text
            self.known[person_name]["updated_at"] = now
        return {"ok": True, "person": person_name, "greeting": text}

    def add_sample(self, name, embedding, greeting="", image_path=None, sample_id=None):
        self.known_dir.mkdir(parents=True, exist_ok=True)
        person_dir = self.known_dir / "people" / safe_name(name)
        sample_dir = person_dir / "samples"
        sample_dir.mkdir(parents=True, exist_ok=True)

        sample_id = sample_id or new_event_id()
        normalized = normalize_embedding(embedding)
        emb_path = sample_dir / f"{safe_name(sample_id)}.npy"
        np.save(emb_path, normalized)

        image_file = ""
        if image_path:
            src = Path(image_path)
            if src.exists():
                suffix = src.suffix or ".jpg"
                dst = sample_dir / f"{safe_name(sample_id)}{suffix}"
                shutil.copyfile(src, dst)
                image_file = str(dst)

        now = datetime.now().isoformat(timespec="seconds")
        sample_meta = {
            "sample_id": sample_id,
            "embedding_file": str(emb_path),
            "image_file": image_file,
            "created_at": now,
        }

        people = self.meta.setdefault("people", {})
        info = people.setdefault(name, {"display_name": name, "greeting": "", "samples": []})
        info["display_name"] = name
        if greeting:
            info["greeting"] = greeting
        info.setdefault("greeting", "")
        info.setdefault("samples", []).append(sample_meta)
        info["updated_at"] = now
        self.save_meta()

        loaded_sample = dict(sample_meta)
        loaded_sample["embedding"] = normalized
        person = self.known.setdefault(name, {"samples": [], "greeting": info.get("greeting", ""), "updated_at": now})
        person["samples"].append(loaded_sample)
        person["greeting"] = info.get("greeting", "")
        person["updated_at"] = now
        return sample_meta

    def match(self, embedding):
        best_name = None
        best_score = -1.0
        normalized = normalize_embedding(embedding)

        for name, info in self.known.items():
            for sample in info.get("samples", []):
                score = cosine_similarity(normalized, sample["embedding"])
                if score > best_score:
                    best_name = name
                    best_score = score

        if best_name and best_score >= self.threshold:
            return {
                "name": best_name,
                "confidence": best_score,
                "greeting": self.known[best_name].get("greeting", ""),
                "is_known": True,
            }

        return {
            "name": "unknown",
            "confidence": best_score,
            "greeting": "",
            "is_known": False,
        }

    def people_summary(self):
        summary = []
        for name, info in sorted(self.known.items()):
            summary.append(
                {
                    "name": name,
                    "sample_count": len(info.get("samples", [])),
                    "greeting": info.get("greeting", ""),
                    "updated_at": info.get("updated_at", ""),
                }
            )
        return summary


class FaceDetector:
    def __init__(self, cascade_path=None, yunet_path=None, input_size=(640, 480), score_threshold=DEFAULT_DETECTOR_THRESHOLD):
        self.cascade_path = Path(cascade_path) if cascade_path else None
        self.yunet_path = Path(yunet_path) if yunet_path else None
        self.input_size = tuple(int(v) for v in input_size)
        self.score_threshold = float(score_threshold)
        self.cascade = None
        self.yunet = None
        self.backend = "none"
        self._detect_lock = threading.Lock()

        if self.yunet_path and cv2 is not None and hasattr(cv2, "FaceDetectorYN_create"):
            try:
                self.yunet = cv2.FaceDetectorYN_create(
                    str(self.yunet_path),
                    "",
                    self.input_size,
                    score_threshold=self.score_threshold,
                    nms_threshold=0.3,
                    top_k=5000,
                )
                self.backend = "opencv_yunet"
            except Exception as exc:  # noqa: BLE001 - fallback keeps node usable.
                LOG.warning("YuNet detector could not be loaded: %s", exc)
                self.yunet = None

        if self.cascade_path and cv2 is not None:
            self.cascade = cv2.CascadeClassifier(str(self.cascade_path))
            if self.cascade.empty():
                LOG.warning("Cascade file could not be loaded: %s", self.cascade_path)
                self.cascade = None
            elif self.yunet is None:
                self.backend = "opencv_cascade"

    @property
    def available(self):
        return self.yunet is not None or self.cascade is not None

    def _letterbox_for_yunet(self, image, input_size=None):
        height, width = image.shape[:2]
        target_width, target_height = tuple(int(v) for v in (input_size or self.input_size))
        if (width, height) == (target_width, target_height):
            return image, 1.0, 0.0, 0.0

        scale = min(float(target_width) / float(width), float(target_height) / float(height))
        resized_width = max(1, int(round(width * scale)))
        resized_height = max(1, int(round(height * scale)))
        resized = cv2.resize(image, (resized_width, resized_height), interpolation=cv2.INTER_AREA)
        canvas_shape = (target_height, target_width) + image.shape[2:]
        canvas = np.zeros(canvas_shape, dtype=image.dtype)
        pad_x = (target_width - resized_width) // 2
        pad_y = (target_height - resized_height) // 2
        canvas[pad_y : pad_y + resized_height, pad_x : pad_x + resized_width] = resized
        return canvas, scale, float(pad_x), float(pad_y)

    @staticmethod
    def _map_yunet_face_to_source(face, scale, pad_x, pad_y, width, height):
        raw = face.astype(np.float32).copy()
        raw[0] = (raw[0] - pad_x) / scale
        raw[1] = (raw[1] - pad_y) / scale
        raw[2] = raw[2] / scale
        raw[3] = raw[3] / scale
        for idx in range(4, min(len(raw) - 1, 14), 2):
            raw[idx] = (raw[idx] - pad_x) / scale
            raw[idx + 1] = (raw[idx + 1] - pad_y) / scale
        x, y, w, h = raw[:4]
        x1 = max(0, min(width, int(x)))
        y1 = max(0, min(height, int(y)))
        x2 = max(0, min(width, int(x + w)))
        y2 = max(0, min(height, int(y + h)))
        return {
            "box": [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)],
            "confidence": float(raw[-1]),
            "raw": raw,
        }

    def detect(self, image, input_size=None):
        with self._detect_lock:
            return self._detect_unlocked(image, input_size=input_size)

    def _detect_unlocked(self, image, input_size=None):
        if cv2 is None:
            raise RuntimeError("OpenCV is not available")
        active_input_size = tuple(int(v) for v in (input_size or self.input_size))
        if self.yunet is not None:
            height, width = image.shape[:2]
            detect_image, scale, pad_x, pad_y = self._letterbox_for_yunet(image, active_input_size)
            try:
                self.yunet.setInputSize(active_input_size)
                _, faces = self.yunet.detect(detect_image)
                if faces is None:
                    return []
                results = []
                for face in faces:
                    results.append(self._map_yunet_face_to_source(face, scale, pad_x, pad_y, width, height))
                return results
            except Exception as exc:  # noqa: BLE001 - fallback keeps field service alive.
                LOG.warning("YuNet detector failed; falling back to cascade detector: %s", exc)
                self.yunet = None
                if self.cascade is not None:
                    self.backend = "opencv_cascade"
                else:
                    self.backend = "unavailable"

        if self.cascade is None:
            return []

        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        rects = self.cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(60, 60),
        )
        faces = []
        for x, y, w, h in rects:
            faces.append({"box": [int(x), int(y), int(x + w), int(y + h)], "confidence": 0.9})
        return faces


def parse_roi_box(value):
    if value is None or value == "":
        return None
    if isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        parts = [part.strip() for part in str(value).split(",")]
    if len(parts) != 4:
        raise ValueError("ROI box must have four comma-separated values")
    try:
        box = [float(part) for part in parts]
    except (TypeError, ValueError) as exc:
        raise ValueError("ROI box values must be numbers") from exc
    if box[2] <= box[0] or box[3] <= box[1]:
        raise ValueError("ROI box must be x1,y1,x2,y2 with x2>x1 and y2>y1")
    return box


def clamp_box(box, width, height):
    x1, y1, x2, y2 = [int(round(float(v))) for v in box]
    x1 = max(0, min(width, x1))
    x2 = max(0, min(width, x2))
    y1 = max(0, min(height, y1))
    y2 = max(0, min(height, y2))
    if x2 <= x1 or y2 <= y1:
        return None
    return [x1, y1, x2, y2]


def resolve_roi_box(box, image):
    roi = parse_roi_box(box)
    if roi is None:
        return None
    height, width = image.shape[:2]
    if all(0.0 <= value <= 1.0 for value in roi):
        roi = [roi[0] * width, roi[1] * height, roi[2] * width, roi[3] * height]
    return clamp_box(roi, width, height)


def offset_face(face, dx, dy):
    mapped = dict(face)
    mapped["box"] = [
        int(face["box"][0]) + int(dx),
        int(face["box"][1]) + int(dy),
        int(face["box"][2]) + int(dx),
        int(face["box"][3]) + int(dy),
    ]
    if "raw" in face:
        raw = np.asarray(face["raw"], dtype=np.float32).copy()
        raw[0] += float(dx)
        raw[1] += float(dy)
        for idx in range(4, min(len(raw) - 1, 14), 2):
            raw[idx] += float(dx)
            raw[idx + 1] += float(dy)
        mapped["raw"] = raw
    return mapped


def expand_box(box, image, scale=2.4):
    height, width = image.shape[:2]
    x1, y1, x2, y2 = [float(v) for v in box]
    box_width = max(1.0, x2 - x1)
    box_height = max(1.0, y2 - y1)
    center_x = (x1 + x2) / 2.0
    center_y = (y1 + y2) / 2.0
    expanded_width = box_width * float(scale)
    expanded_height = box_height * float(scale)
    return clamp_box(
        [
            center_x - expanded_width / 2.0,
            center_y - expanded_height / 2.0,
            center_x + expanded_width / 2.0,
            center_y + expanded_height / 2.0,
        ],
        width,
        height,
    )


class FaceRoiPlanner:
    def __init__(self, enabled=True, static_roi=None, history_frames=6, expand_scale=2.4, roi_input_size=(360, 480)):
        self.enabled = bool(enabled)
        self.static_roi = parse_roi_box(static_roi)
        self.history_frames = max(0, int(history_frames))
        self.expand_scale = max(1.0, float(expand_scale))
        self.roi_input_size = tuple(int(v) for v in roi_input_size) if roi_input_size else None
        self._recent_box = None
        self._recent_ttl = 0
        self._lock = threading.Lock()
        self._last_detection = {"mode": "full_frame", "source": "none", "roi": None, "candidates": 1}

    @classmethod
    def from_env(cls):
        return cls(
            enabled=parse_bool(os.environ.get("FACE_ROI_ENABLED", "1")),
            static_roi=os.environ.get("FACE_ROI_BOX", ""),
            history_frames=_env_int("FACE_ROI_HISTORY_FRAMES", 6),
            expand_scale=_env_float("FACE_ROI_EXPAND_SCALE", 2.4),
            roi_input_size=(
                _env_int("FACE_ROI_DETECTOR_WIDTH", 360),
                _env_int("FACE_ROI_DETECTOR_HEIGHT", 480),
            ),
        )

    def as_dict(self):
        with self._lock:
            recent_box = list(self._recent_box) if self._recent_box else None
            last_detection = dict(self._last_detection)
        return {
            "enabled": self.enabled,
            "static_roi": list(self.static_roi) if self.static_roi else None,
            "history_frames": self.history_frames,
            "expand_scale": self.expand_scale,
            "roi_input_size": list(self.roi_input_size) if self.roi_input_size else None,
            "recent_box": recent_box,
            "last_detection": last_detection,
        }

    def _candidate_rois(self, image):
        if not self.enabled:
            return []
        candidates = []
        with self._lock:
            recent_box = list(self._recent_box) if self._recent_box and self._recent_ttl > 0 else None
        if recent_box:
            roi = expand_box(recent_box, image, self.expand_scale)
            if roi:
                candidates.append(("recent", roi))
        static_roi = resolve_roi_box(self.static_roi, image) if self.static_roi else None
        if static_roi and static_roi not in [item[1] for item in candidates]:
            candidates.append(("static", static_roi))
        return candidates

    def _record(self, faces, meta):
        with self._lock:
            self._last_detection = dict(meta)
            if faces:
                self._recent_box = list(max(faces, key=lambda face: face["box"][2] - face["box"][0])["box"])
                self._recent_ttl = self.history_frames
            elif self._recent_ttl > 0:
                self._recent_ttl -= 1
                if self._recent_ttl <= 0:
                    self._recent_box = None

    def record(self, faces, meta):
        self._record(faces, meta)

    def detect(self, image, detector):
        candidates = self._candidate_rois(image)
        for index, (source, roi) in enumerate(candidates, start=1):
            x1, y1, x2, y2 = roi
            crop = image[y1:y2, x1:x2]
            faces = detector.detect(crop, input_size=self.roi_input_size)
            if faces:
                mapped = [offset_face(face, x1, y1) for face in faces]
                meta = {"mode": "roi", "source": source, "roi": roi, "candidates": index}
                self._record(mapped, meta)
                return mapped, meta

        faces = detector.detect(image)
        meta = {"mode": "full_frame", "source": "fallback" if candidates else "none", "roi": None, "candidates": len(candidates) + 1}
        self._record(faces, meta)
        return faces, meta


def detect_faces(image, detector, roi_planner=None):
    if roi_planner is None:
        faces = detector.detect(image)
        return faces, {"mode": "full_frame", "source": "none", "roi": None, "candidates": 1}
    return roi_planner.detect(image, detector)


class FaceRecognizer:
    def __init__(self, model_path=None):
        self.model_path = Path(model_path) if model_path else None
        self.recognizer = None
        self.backend = "normalized_grayscale_embedding"

        if self.model_path and cv2 is not None and hasattr(cv2, "FaceRecognizerSF_create"):
            try:
                self.recognizer = cv2.FaceRecognizerSF_create(str(self.model_path), "")
                self.backend = "opencv_sface"
            except Exception as exc:  # noqa: BLE001 - fallback keeps node usable.
                LOG.warning("SFace recognizer could not be loaded: %s", exc)
                self.recognizer = None

    def extract(self, image, face):
        if self.recognizer is not None and "raw" in face:
            aligned = self.recognizer.alignCrop(image, face["raw"])
            feature = self.recognizer.feature(aligned)
            return normalize_embedding(feature.reshape(-1))
        return extract_embedding(crop_face(image, face["box"]))


def extract_embedding(face_image, size=32):
    if face_image.size == 0:
        return np.zeros(size * size, dtype=np.float32)

    if face_image.ndim == 3:
        if cv2 is not None:
            gray = cv2.cvtColor(face_image, cv2.COLOR_BGR2GRAY)
        else:
            gray = face_image.mean(axis=2).astype(np.uint8)
    else:
        gray = face_image

    if cv2 is None:
        rows = np.linspace(0, gray.shape[0] - 1, size).astype(np.int32)
        cols = np.linspace(0, gray.shape[1] - 1, size).astype(np.int32)
        resized = gray[rows][:, cols]
    else:
        resized = cv2.resize(gray, (size, size), interpolation=cv2.INTER_AREA)

    return normalize_embedding(resized.astype(np.float32).reshape(-1) / 255.0)


class CameraReader:
    def __init__(self, device, width=640, height=480, fps=15, rotate=0):
        self.device = device
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self.rotate = parse_rotation(rotate)
        self._cap = None
        self._lock = threading.Lock()

    def open(self):
        if cv2 is None:
            raise RuntimeError("OpenCV is not available")
        if self._cap is not None and self._cap.isOpened():
            return self._cap

        device = self.device
        use_gstreamer = isinstance(device, str) and device.startswith("gst:")
        if use_gstreamer:
            device = device[4:]
            api = cv2.CAP_GSTREAMER if hasattr(cv2, "CAP_GSTREAMER") else 0
        else:
            api = cv2.CAP_V4L2 if hasattr(cv2, "CAP_V4L2") else 0

        self._cap = cv2.VideoCapture(device, api)
        if self.width and not use_gstreamer:
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        if self.height and not use_gstreamer:
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        if self.fps and not use_gstreamer:
            self._cap.set(cv2.CAP_PROP_FPS, self.fps)
        return self._cap

    def read(self):
        with self._lock:
            cap = self.open()
            ok, frame = cap.read()
            if not ok:
                self.release()
                cap = self.open()
                ok, frame = cap.read()
            if not ok:
                raise RuntimeError(f"Cannot read frame from {self.device}")
            return rotate_image(frame, self.rotate)

    def set_rotation(self, rotate):
        with self._lock:
            self.rotate = parse_rotation(rotate)
            return self.rotate

    def release(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None


def format_timestamp_label(timestamp=None):
    value = timestamp or datetime.now().isoformat(timespec="seconds")
    return str(value).replace("T", " ")[:19]


def overlay_timestamp(image, timestamp=None):
    if cv2 is None:
        return image
    output = image.copy()
    height, width = output.shape[:2]
    text = format_timestamp_label(timestamp)
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = max(0.45, min(width, height) / 900.0)
    thickness = max(1, int(round(scale * 2)))
    (text_width, text_height), baseline = cv2.getTextSize(text, font, scale, thickness)
    margin = max(8, int(round(min(width, height) * 0.02)))
    max_text_width = max(1, width - 2 * margin)
    if text_width > max_text_width:
        scale = max(0.18, scale * (max_text_width / float(text_width)))
        thickness = max(1, int(round(scale * 2)))
        (text_width, text_height), baseline = cv2.getTextSize(text, font, scale, thickness)
    x = margin
    y = height - margin
    cv2.rectangle(
        output,
        (x - margin // 2, y - text_height - baseline - margin // 2),
        (x + text_width + margin // 2, y + baseline + margin // 2),
        (0, 0, 0),
        -1,
    )
    cv2.putText(output, text, (x, y), font, scale, (255, 255, 255), thickness, cv2.LINE_AA)
    return output


def encode_jpeg(image, quality=85, timestamp=None):
    if cv2 is None:
        raise RuntimeError("OpenCV is not available")
    if timestamp is not None:
        image = overlay_timestamp(image, timestamp)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    if not ok:
        raise RuntimeError("Failed to encode JPEG")
    return encoded.tobytes()


def timestamp_jpeg_bytes(image_bytes, timestamp=None, quality=85):
    if cv2 is None or timestamp is None:
        return image_bytes
    data = np.frombuffer(image_bytes, np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        return image_bytes
    return encode_jpeg(image, quality=quality, timestamp=timestamp)


def decode_image(image_bytes):
    if cv2 is None:
        raise RuntimeError("OpenCV is not available")
    data = np.frombuffer(image_bytes, np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("invalid image")
    return image


def crop_face(image, box):
    h, w = image.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in box]
    x1, x2 = max(0, x1), min(w, x2)
    y1, y2 = max(0, y1), min(h, y2)
    return image[y1:y2, x1:x2]


def new_event_id():
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{stamp}_{uuid.uuid4().hex[:8]}"


def face_quality(image, box):
    x1, y1, x2, y2 = [int(v) for v in box]
    quality = {
        "face_width": max(0, x2 - x1),
        "face_height": max(0, y2 - y1),
        "blur_score": None,
        "brightness": None,
    }
    if image is None or cv2 is None:
        return quality
    crop = crop_face(image, box)
    if crop.size == 0:
        return quality
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    quality["blur_score"] = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    quality["brightness"] = float(gray.mean())
    return quality


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def _env_int(name, default):
    try:
        return int(float(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return int(default)


class FaceQualityGate:
    def __init__(
        self,
        min_detector_confidence=DEFAULT_DETECTOR_THRESHOLD,
        min_face_width=DEFAULT_MIN_FACE_SIZE,
        min_face_height=DEFAULT_MIN_FACE_SIZE,
        min_aspect_ratio=DEFAULT_MIN_FACE_ASPECT,
        max_aspect_ratio=DEFAULT_MAX_FACE_ASPECT,
        min_brightness=DEFAULT_MIN_BRIGHTNESS,
        max_brightness=DEFAULT_MAX_BRIGHTNESS,
        min_blur_score=DEFAULT_MIN_BLUR_SCORE,
    ):
        self.min_detector_confidence = float(min_detector_confidence)
        self.min_face_width = int(min_face_width)
        self.min_face_height = int(min_face_height)
        self.min_aspect_ratio = float(min_aspect_ratio)
        self.max_aspect_ratio = float(max_aspect_ratio)
        self.min_brightness = float(min_brightness)
        self.max_brightness = float(max_brightness)
        self.min_blur_score = float(min_blur_score)

    @classmethod
    def from_env(cls):
        detector_threshold = _env_float("FACE_DETECTOR_THRESHOLD", DEFAULT_DETECTOR_THRESHOLD)
        return cls(
            min_detector_confidence=_env_float("FACE_MIN_DETECTOR_CONFIDENCE", detector_threshold),
            min_face_width=_env_int("FACE_MIN_FACE_WIDTH", DEFAULT_MIN_FACE_SIZE),
            min_face_height=_env_int("FACE_MIN_FACE_HEIGHT", DEFAULT_MIN_FACE_SIZE),
            min_aspect_ratio=_env_float("FACE_MIN_ASPECT_RATIO", DEFAULT_MIN_FACE_ASPECT),
            max_aspect_ratio=_env_float("FACE_MAX_ASPECT_RATIO", DEFAULT_MAX_FACE_ASPECT),
            min_brightness=_env_float("FACE_MIN_BRIGHTNESS", DEFAULT_MIN_BRIGHTNESS),
            max_brightness=_env_float("FACE_MAX_BRIGHTNESS", DEFAULT_MAX_BRIGHTNESS),
            min_blur_score=_env_float("FACE_MIN_BLUR_SCORE", DEFAULT_MIN_BLUR_SCORE),
        )

    def as_dict(self):
        return {
            "min_detector_confidence": self.min_detector_confidence,
            "min_face_width": self.min_face_width,
            "min_face_height": self.min_face_height,
            "min_aspect_ratio": self.min_aspect_ratio,
            "max_aspect_ratio": self.max_aspect_ratio,
            "min_brightness": self.min_brightness,
            "max_brightness": self.max_brightness,
            "min_blur_score": self.min_blur_score,
        }

    def evaluate(self, image, face):
        quality = face_quality(image, face.get("box", [0, 0, 0, 0]))
        detector_confidence = float(face.get("confidence", 0.0) or 0.0)
        width = int(quality.get("face_width") or 0)
        height = int(quality.get("face_height") or 0)
        aspect_ratio = float(width / height) if height > 0 else 0.0

        result = {
            "accepted": False,
            "reason": "",
            "detector_confidence": detector_confidence,
            "box": [int(v) for v in face.get("box", [])],
            "quality": quality,
        }

        if detector_confidence < self.min_detector_confidence:
            result["reason"] = "detector_confidence"
            return result
        if width < self.min_face_width or height < self.min_face_height:
            result["reason"] = "face_size"
            return result
        if aspect_ratio < self.min_aspect_ratio or aspect_ratio > self.max_aspect_ratio:
            result["reason"] = "face_aspect_ratio"
            return result

        brightness = quality.get("brightness")
        if brightness is not None and (brightness < self.min_brightness or brightness > self.max_brightness):
            result["reason"] = "brightness"
            return result

        blur_score = quality.get("blur_score")
        if blur_score is not None and blur_score < self.min_blur_score:
            result["reason"] = "blur"
            return result

        result["accepted"] = True
        return result


class FaceEventStore:
    def __init__(self, data_dir, max_events=500):
        self.data_dir = Path(data_dir)
        self.event_dir = self.data_dir / "face_events"
        self.events_path = self.event_dir / "events.jsonl"
        self.crops_dir = self.event_dir / "crops"
        self.thumbs_dir = self.event_dir / "thumbs"
        self.embeddings_dir = self.event_dir / "embeddings"
        self.max_events = int(max_events)

    def ensure_dirs(self):
        self.crops_dir.mkdir(parents=True, exist_ok=True)
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)
        self.embeddings_dir.mkdir(parents=True, exist_ok=True)

    def read_events(self):
        if not self.events_path.exists():
            return []
        events = []
        with self.events_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    LOG.warning("Skipping malformed face event line")
        return events

    def write_events(self, events):
        self.event_dir.mkdir(parents=True, exist_ok=True)
        with self.events_path.open("w", encoding="utf-8") as f:
            for event in events[-self.max_events :]:
                f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")

    def add_event(self, image, face, embedding, match, source="poller", event_id=None):
        self.ensure_dirs()
        event_id = event_id or new_event_id()
        timestamp = datetime.now().isoformat(timespec="seconds")
        embedding_file = self.embeddings_dir / f"{safe_name(event_id)}.npy"
        np.save(embedding_file, normalize_embedding(embedding))

        crop_path = ""
        thumb_path = ""
        if image is not None and cv2 is not None:
            crop = crop_face(image, face["box"])
            if crop.size:
                crop_path = str(self.crops_dir / f"{safe_name(event_id)}.jpg")
                thumb_path = str(self.thumbs_dir / f"{safe_name(event_id)}.jpg")
                cv2.imwrite(crop_path, crop)
                thumb = cv2.resize(crop, (160, 160))
                cv2.imwrite(thumb_path, thumb)

        classification = "known" if match.get("is_known") else "unknown"
        event = {
            "event_id": event_id,
            "timestamp": timestamp,
            "classification": classification,
            "name": match.get("name", "unknown"),
            "confidence": float(match.get("confidence", -1.0)),
            "detector_confidence": float(face.get("confidence", 0.0)),
            "box": [int(v) for v in face.get("box", [])],
            "crop_path": crop_path,
            "thumb_path": thumb_path,
            "embedding_file": str(embedding_file),
            "quality": face_quality(image, face.get("box", [0, 0, 0, 0])),
            "source": source,
        }
        events = self.read_events()
        events.append(event)
        self.write_events(events)
        return event

    def list_events(self, status="all", limit=50):
        events = list(reversed(self.read_events()))
        if status and status != "all":
            events = [event for event in events if event.get("classification") == status]
        return events[: int(limit)]

    def get_event(self, event_id):
        for event in self.read_events():
            if event.get("event_id") == event_id:
                return event
        return None

    def update_event(self, event_id, updates):
        events = self.read_events()
        updated = None
        for event in events:
            if event.get("event_id") == event_id:
                event.update(updates)
                updated = event
                break
        if updated is not None:
            self.write_events(events)
        return updated


def save_face_event(data_dir, image, face, embedding, match, source="poller"):
    return FaceEventStore(data_dir).add_event(image, face, embedding, match, source=source)


def apply_face_annotations(event_store, face_store, items):
    results = []
    for item in items:
        event_id = str(item.get("event_id", "")).strip()
        action = str(item.get("action", "")).strip()
        event = event_store.get_event(event_id)
        if not event:
            results.append({"event_id": event_id, "action": action, "status": "failed", "error": "event not found"})
            continue

        if action in {"assign_existing", "create_person", "reassign"}:
            person = str(item.get("person", "")).strip()
            if not person:
                results.append({"event_id": event_id, "action": action, "status": "failed", "error": "missing person"})
                continue
            embedding_file = Path(event.get("embedding_file", ""))
            if not embedding_file.exists():
                results.append({"event_id": event_id, "action": action, "status": "failed", "error": "embedding not found"})
                continue
            face_store.add_sample(
                person,
                np.load(embedding_file),
                item.get("greeting", ""),
                image_path=event.get("crop_path") or None,
                sample_id=event_id,
            )
            event_store.update_event(
                event_id,
                {
                    "classification": "corrected",
                    "name": person,
                    "annotated_at": datetime.now().isoformat(timespec="seconds"),
                    "annotation_action": action,
                },
            )
            results.append({"event_id": event_id, "action": action, "status": "applied", "person": person})
            continue

        if action == "keep_unknown":
            event_store.update_event(
                event_id,
                {
                    "classification": "ignored",
                    "annotated_at": datetime.now().isoformat(timespec="seconds"),
                    "annotation_action": action,
                },
            )
            results.append({"event_id": event_id, "action": action, "status": "applied"})
            continue

        if action == "delete_event":
            event_store.update_event(
                event_id,
                {
                    "classification": "deleted",
                    "annotated_at": datetime.now().isoformat(timespec="seconds"),
                    "annotation_action": action,
                },
            )
            results.append({"event_id": event_id, "action": action, "status": "applied"})
            continue

        if action == "mark_false_positive":
            event_store.update_event(
                event_id,
                {
                    "classification": "false_positive",
                    "annotated_at": datetime.now().isoformat(timespec="seconds"),
                    "annotation_action": action,
                },
            )
            results.append({"event_id": event_id, "action": action, "status": "applied"})
            continue

        results.append({"event_id": event_id, "action": action, "status": "failed", "error": "unsupported action"})
    return {"ok": all(item["status"] == "applied" for item in results), "results": results}


def preview_face_annotations(event_store, items):
    allowed = {"assign_existing", "create_person", "reassign", "keep_unknown", "delete_event", "mark_false_positive"}
    needs_person = {"assign_existing", "create_person", "reassign"}
    results = []
    for item in items:
        event_id = str(item.get("event_id", "")).strip()
        action = str(item.get("action", "")).strip()
        error = ""
        if action not in allowed:
            error = "unsupported action"
        elif not event_id or event_store.get_event(event_id) is None:
            error = "event not found"
        elif action in needs_person and not str(item.get("person", "")).strip():
            error = "missing person"
        results.append({"event_id": event_id, "action": action, "ok": not error, "error": error})
    return {"ok": all(item["ok"] for item in results), "items": results}


def save_unknown_face(data_dir, image, face):
    unknown_dir = Path(data_dir) / "unknown_visitors"
    unknown_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = unknown_dir / f"{stamp}.jpg"
    if cv2 is not None:
        cv2.imwrite(str(path), crop_face(image, face["box"]))
    return str(path)


def recognize_image(image, detector, recognizer, store, data_dir, quality_gate=None, roi_planner=None):
    event_store = FaceEventStore(data_dir)
    announcement = FaceAnnouncementConfig(data_dir).load()
    quality_gate = quality_gate or FaceQualityGate.from_env()

    def process_faces(candidate_faces):
        results = []
        filtered = []
        for face in candidate_faces:
            gate_result = quality_gate.evaluate(image, face)
            if not gate_result["accepted"]:
                filtered.append(gate_result)
                continue
            embedding = recognizer.extract(image, face)
            match = store.match(embedding)
            add_announcement_fields(match, announcement)
            match["box"] = face["box"]
            match["detector_confidence"] = face.get("confidence", 0.0)
            event = event_store.add_event(image, face, embedding, match)
            match["event_id"] = event["event_id"]
            match["thumb_path"] = event.get("thumb_path", "")
            if not match["is_known"]:
                match["photo_saved"] = save_unknown_face(data_dir, image, face)
            results.append(match)
        return results, filtered

    faces, detection_meta = detect_faces(image, detector, roi_planner)
    results, filtered = process_faces(faces)
    if roi_planner is not None and detection_meta.get("mode") == "roi" and faces and not results:
        full_frame_faces = detector.detect(image)
        full_frame_meta = {
            "mode": "full_frame",
            "source": "quality_fallback",
            "roi": None,
            "candidates": int(detection_meta.get("candidates", 1)) + 1,
        }
        full_frame_results, full_frame_filtered = process_faces(full_frame_faces)
        faces = full_frame_faces
        results = full_frame_results
        filtered = full_frame_filtered
        detection_meta = full_frame_meta
        roi_planner.record(faces, detection_meta)

    return {"faces": len(faces), "recognized": results, "filtered": filtered, "detection": detection_meta}


def post_webhook(url, token, payload):
    if not url:
        return
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=5) as response:
        response.read()


class FacePoller(threading.Thread):
    def __init__(self, camera, detector, recognizer, store, data_dir, webhook_url, token="", interval=1.0, roi_planner=None):
        super().__init__(daemon=True)
        self.camera = camera
        self.detector = detector
        self.recognizer = recognizer
        self.store = store
        self.data_dir = data_dir
        self.webhook_url = webhook_url
        self.token = token
        self.interval = float(interval)
        self.cooldown = {}
        self.roi_planner = roi_planner

    def run(self):
        LOG.info("Camera polling started")
        while True:
            try:
                frame = self.camera.read()
                result = recognize_image(frame, self.detector, self.recognizer, self.store, self.data_dir, roi_planner=self.roi_planner)
                for person in result["recognized"]:
                    now = time.time()
                    name = person["name"]
                    if now - self.cooldown.get(name, 0) < 30:
                        continue
                    self.cooldown[name] = now
                    post_webhook(self.webhook_url, self.token, person)
                    LOG.info("Detected %s confidence=%.3f", name, person["confidence"])
            except (RuntimeError, urllib.error.URLError, TimeoutError) as exc:
                LOG.warning("Polling iteration failed: %s", exc)
            time.sleep(self.interval)


def parse_image_upload(headers, body):
    content_type = headers.get("Content-Type", "")
    if content_type.startswith("multipart/form-data"):
        form = cgi.FieldStorage(
            fp=io.BytesIO(body),
            headers=headers,
            environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": content_type},
        )
        for field_name in ("image", "file"):
            item = form[field_name] if field_name in form else None
            if item is not None and getattr(item, "file", None):
                return item.file.read(), form
        raise ValueError("missing image field")
    return body, None


def make_handler(camera, detector, recognizer, store, data_dir, env_path=None, roi_planner=None):
    event_store = FaceEventStore(data_dir)
    announcement_config = FaceAnnouncementConfig(data_dir)
    face_env_path = Path(env_path) if env_path else DEFAULT_FACE_ENV_PATH

    class SmartLabFaceHandler(BaseHTTPRequestHandler):
        server_version = "SmartLabFaceNode/0.1"

        def log_message(self, fmt, *args):
            LOG.info("%s - %s", self.address_string(), fmt % args)

        def send_json(self, payload, status=200):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def send_error_json(self, status, message):
            self.send_json({"error": message}, status=status)

        def send_file(self, path, content_type, timestamp=None):
            file_path = Path(path)
            if not path or not file_path.exists():
                self.send_error_json(404, "image not found")
                return
            body = timestamp_jpeg_bytes(file_path.read_bytes(), timestamp)
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/api/health":
                events = event_store.read_events()
                people = store.people_summary()
                self.send_json(
                    {
                        "status": "ok",
                        "camera_device": str(camera.device),
                        "camera_rotate": parse_rotation(getattr(camera, "rotate", 0)),
                        "known_faces": len(store.known),
                        "known_people": len(people),
                        "known_samples": sum(person.get("sample_count", 0) for person in people),
                        "events_total": len(events),
                        "unknown_events": sum(1 for event in events if event.get("classification") == "unknown"),
                        "false_positive_events": sum(1 for event in events if event.get("classification") == "false_positive"),
                        "face_db_schema_version": 2,
                        "detector": {
                            "backend": detector.backend,
                            "available": detector.available,
                            "score_threshold": getattr(detector, "score_threshold", None),
                            "cascade_path": str(detector.cascade_path) if detector.cascade_path else None,
                            "yunet_path": str(detector.yunet_path) if detector.yunet_path else None,
                        },
                        "quality_gate": FaceQualityGate.from_env().as_dict(),
                        "roi": roi_planner.as_dict() if roi_planner is not None else {"enabled": False},
                        "recognizer_backend": recognizer.backend,
                        "recognizer_model": str(recognizer.model_path) if recognizer.model_path else None,
                    }
                )
                return

            if parsed.path == "/api/camera/config":
                self.send_json(camera_config_payload(camera, face_env_path))
                return

            if parsed.path == "/api/faces/events":
                query = urllib.parse.parse_qs(parsed.query)
                status = query.get("status", ["all"])[0]
                try:
                    limit = int(query.get("limit", ["50"])[0])
                except ValueError:
                    limit = 50
                self.send_json({"ok": True, "events": event_store.list_events(status=status, limit=limit)})
                return

            if parsed.path == "/api/faces/people":
                self.send_json({"ok": True, "people": store.people_summary()})
                return

            if parsed.path == "/api/faces/announcement-config":
                self.send_json({"ok": True, "config": announcement_config.load()})
                return

            if parsed.path == "/api/maintenance/status":
                self.send_json(run_smartlabctl_json(["status", "--json"], timeout=30))
                return

            if parsed.path == "/api/maintenance/service/status":
                query = urllib.parse.parse_qs(parsed.query)
                module = query.get("module", ["all"])[0]
                if module not in {"face", "audio", "voice", "all"}:
                    self.send_error_json(400, "invalid module")
                    return
                self.send_json(run_smartlabctl_json(["service", "status", module, "--json"], timeout=30))
                return

            match = re.fullmatch(r"/api/faces/events/([^/]+)/(thumb|image)", parsed.path)
            if match:
                event_id = urllib.parse.unquote(match.group(1))
                image_kind = match.group(2)
                event = event_store.get_event(event_id)
                path_key = "thumb_path" if image_kind == "thumb" else "crop_path"
                self.send_file(event.get(path_key, "") if event else "", "image/jpeg", timestamp=event.get("timestamp") if event else None)
                return

            if parsed.path == "/api/snapshot":
                try:
                    frame = camera.read()
                    body = encode_jpeg(frame, timestamp=datetime.now().isoformat(timespec="seconds"))
                except Exception as exc:  # noqa: BLE001 - HTTP boundary should return JSON.
                    self.send_error_json(500, str(exc))
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            self.send_error_json(404, "not found")

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)

            if parsed.path in {"/api/faces/annotations/preview", "/api/faces/annotations/apply"}:
                try:
                    payload = json.loads(body.decode("utf-8") or "{}")
                    items = payload.get("items", [])
                    if not isinstance(items, list):
                        raise ValueError("items must be a list")
                    if parsed.path.endswith("/preview"):
                        self.send_json(preview_face_annotations(event_store, items))
                    else:
                        self.send_json(apply_face_annotations(event_store, store, items))
                except Exception as exc:  # noqa: BLE001 - HTTP boundary should return JSON.
                    self.send_error_json(400, str(exc))
                return

            if parsed.path == "/api/faces/announcement-config":
                try:
                    payload = json.loads(body.decode("utf-8") or "{}")
                    self.send_json({"ok": True, "config": announcement_config.save(payload)})
                except Exception as exc:  # noqa: BLE001 - HTTP boundary should return JSON.
                    self.send_error_json(400, str(exc))
                return

            if parsed.path == "/api/camera/config":
                try:
                    payload = json.loads(body.decode("utf-8") or "{}")
                    rotation = parse_rotation(payload.get("rotate", getattr(camera, "rotate", 0)))
                    persist = parse_bool(payload.get("persist", True))
                    if persist:
                        set_env_value(face_env_path, "CAMERA_ROTATE", rotation)
                    apply_camera_rotation(camera, rotation)
                    self.send_json(camera_config_payload(camera, face_env_path, persisted=persist))
                except Exception as exc:  # noqa: BLE001 - HTTP boundary should return JSON.
                    self.send_error_json(400, str(exc))
                return

            if parsed.path == "/api/faces/people/announcement":
                try:
                    payload = json.loads(body.decode("utf-8") or "{}")
                    result = store.set_person_greeting(payload.get("person", ""), payload.get("greeting", ""))
                    self.send_json(result, status=200 if result.get("ok") else 400)
                except Exception as exc:  # noqa: BLE001 - HTTP boundary should return JSON.
                    self.send_error_json(400, str(exc))
                return

            if parsed.path == "/api/maintenance/service/restart":
                try:
                    payload = json.loads(body.decode("utf-8") or "{}")
                    module = str(payload.get("module", "")).strip()
                    if module not in {"face", "audio", "voice", "all"}:
                        raise ValueError("invalid module")
                    args = ["service", "restart", module, "--json"]
                    if module in {"face", "all"}:
                        schedule_smartlabctl(args)
                        self.send_json({"ok": True, "scheduled": True, "module": module})
                    else:
                        self.send_json(run_smartlabctl_json(args, timeout=60))
                except Exception as exc:  # noqa: BLE001 - HTTP boundary should return JSON.
                    self.send_error_json(400, str(exc))
                return

            if parsed.path == "/api/recognize":
                try:
                    image_bytes, _ = parse_image_upload(self.headers, body)
                    image = decode_image(image_bytes)
                    self.send_json(recognize_image(image, detector, recognizer, store, data_dir, roi_planner=roi_planner))
                except Exception as exc:  # noqa: BLE001 - HTTP boundary should return JSON.
                    self.send_error_json(400, str(exc))
                return

            if parsed.path == "/api/register":
                query = urllib.parse.parse_qs(parsed.query)
                try:
                    image_bytes, form = parse_image_upload(self.headers, body)
                    name = query.get("name", [""])[0]
                    greeting = query.get("greeting", [""])[0]
                    if form is not None:
                        if "name" in form:
                            name = form.getfirst("name", name)
                        if "greeting" in form:
                            greeting = form.getfirst("greeting", greeting)
                    if not name:
                        raise ValueError("missing name")
                    image = decode_image(image_bytes)
                    faces, _detection_meta = detect_faces(image, detector, roi_planner)
                    if not faces:
                        raise ValueError("no face detected")
                    embedding = recognizer.extract(image, faces[0])
                    store.add(name, embedding, greeting)
                    self.send_json({"status": "ok", "name": name, "faces": len(faces)})
                except Exception as exc:  # noqa: BLE001 - HTTP boundary should return JSON.
                    self.send_error_json(400, str(exc))
                return

            self.send_error_json(404, "not found")

    return SmartLabFaceHandler


def probe(camera, detector, recognizer, store, data_dir, snapshot_path=None):
    frame = camera.read()
    result = recognize_image(frame, detector, recognizer, store, data_dir)
    if snapshot_path:
        Path(snapshot_path).parent.mkdir(parents=True, exist_ok=True)
        with open(snapshot_path, "wb") as f:
            f.write(encode_jpeg(frame))
    print(
        json.dumps(
            {
                "camera_device": str(camera.device),
                "frame_shape": list(frame.shape),
                "detector_available": detector.available,
                "detector_backend": detector.backend,
                "cascade_path": str(detector.cascade_path) if detector.cascade_path else None,
                "yunet_path": str(detector.yunet_path) if detector.yunet_path else None,
                "recognizer_backend": recognizer.backend,
                "recognizer_model": str(recognizer.model_path) if recognizer.model_path else None,
                **result,
            },
            ensure_ascii=False,
        )
    )


def build_arg_parser():
    parser = argparse.ArgumentParser(description="SmartLab RK1126B face node")
    parser.add_argument("--host", default=os.environ.get("FACE_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("FACE_PORT", "5000")))
    parser.add_argument("--camera", default=os.environ.get("CAMERA_DEVICE", "0"))
    parser.add_argument("--width", type=int, default=int(os.environ.get("CAMERA_WIDTH", "640")))
    parser.add_argument("--height", type=int, default=int(os.environ.get("CAMERA_HEIGHT", "480")))
    parser.add_argument("--fps", type=int, default=int(os.environ.get("CAMERA_FPS", "15")))
    parser.add_argument("--rotate", type=parse_rotation, default=parse_rotation(os.environ.get("CAMERA_ROTATE", "0")))
    parser.add_argument("--detector-width", type=int, default=int(os.environ.get("FACE_DETECTOR_WIDTH", "640")))
    parser.add_argument("--detector-height", type=int, default=int(os.environ.get("FACE_DETECTOR_HEIGHT", "480")))
    parser.add_argument("--roi-enabled", default=os.environ.get("FACE_ROI_ENABLED", "1"))
    parser.add_argument("--roi-box", default=os.environ.get("FACE_ROI_BOX", ""))
    parser.add_argument("--roi-history-frames", type=int, default=int(os.environ.get("FACE_ROI_HISTORY_FRAMES", "6")))
    parser.add_argument("--roi-expand-scale", type=float, default=float(os.environ.get("FACE_ROI_EXPAND_SCALE", "2.4")))
    parser.add_argument("--roi-detector-width", type=int, default=int(os.environ.get("FACE_ROI_DETECTOR_WIDTH", "360")))
    parser.add_argument("--roi-detector-height", type=int, default=int(os.environ.get("FACE_ROI_DETECTOR_HEIGHT", "480")))
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    parser.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR))
    parser.add_argument("--cascade", default=os.environ.get("FACE_CASCADE", ""))
    parser.add_argument("--yunet-model", default=os.environ.get("YUNET_MODEL", ""))
    parser.add_argument("--sface-model", default=os.environ.get("SFACE_MODEL", ""))
    parser.add_argument("--similarity-threshold", type=float, default=float(os.environ.get("SIMILARITY_THRESHOLD", "0.45")))
    parser.add_argument("--detector-threshold", type=float, default=float(os.environ.get("FACE_DETECTOR_THRESHOLD", str(DEFAULT_DETECTOR_THRESHOLD))))
    parser.add_argument("--poll", action="store_true", default=os.environ.get("FACE_POLL", "") == "1")
    parser.add_argument("--poll-interval", type=float, default=float(os.environ.get("POLL_INTERVAL", "1.0")))
    parser.add_argument("--ha-webhook", default=os.environ.get("HA_WEBHOOK", ""))
    parser.add_argument("--ha-token", default=os.environ.get("HA_TOKEN", ""))
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--snapshot", default="")
    return parser


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)

    data_dir = Path(args.data_dir)
    model_dir = Path(args.model_dir)
    cascade_path = find_cascade_path(model_dir, args.cascade)
    yunet_path = find_model_path(model_dir, args.yunet_model, "face_detection_yunet_2023mar.onnx")
    sface_path = find_model_path(model_dir, args.sface_model, "face_recognition_sface_2021dec.onnx")

    camera = CameraReader(parse_camera_device(args.camera), args.width, args.height, args.fps, args.rotate)
    detector = FaceDetector(cascade_path, yunet_path, input_size=(args.detector_width, args.detector_height), score_threshold=args.detector_threshold)
    roi_planner = FaceRoiPlanner(
        enabled=parse_bool(args.roi_enabled),
        static_roi=args.roi_box,
        history_frames=args.roi_history_frames,
        expand_scale=args.roi_expand_scale,
        roi_input_size=(args.roi_detector_width, args.roi_detector_height),
    )
    recognizer = FaceRecognizer(sface_path)
    store = FaceStore(data_dir, args.similarity_threshold)

    if args.probe:
        probe(camera, detector, recognizer, store, data_dir, args.snapshot)
        return 0

    if args.poll:
        if not args.ha_webhook:
            LOG.warning("FACE_POLL is enabled but HA_WEBHOOK is empty")
        FacePoller(
            camera,
            detector,
            recognizer,
            store,
            data_dir,
            args.ha_webhook,
            args.ha_token,
            args.poll_interval,
            roi_planner=roi_planner,
        ).start()

    handler = make_handler(camera, detector, recognizer, store, data_dir, roi_planner=roi_planner)
    server = ThreadingHTTPServer((args.host, args.port), handler)
    LOG.info("Serving SmartLab face node on %s:%s camera=%s", args.host, args.port, args.camera)
    try:
        server.serve_forever()
    finally:
        camera.release()

    return 0


if __name__ == "__main__":
    sys.exit(main())

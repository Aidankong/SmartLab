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
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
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


def parse_camera_device(value):
    text = str(value).strip()
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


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


class FaceStore:
    def __init__(self, data_dir, threshold=0.45):
        self.data_dir = Path(data_dir)
        self.known_dir = self.data_dir / "known_faces"
        self.meta_path = self.known_dir / "faces_meta.json"
        self.threshold = float(threshold)
        self.known = {}
        self.load()

    def load(self):
        self.known = {}
        if not self.meta_path.exists():
            return

        with self.meta_path.open("r", encoding="utf-8") as f:
            meta = json.load(f)

        for name, info in meta.items():
            emb_path = Path(info["embedding_file"])
            if emb_path.exists():
                self.known[name] = {
                    "embedding": normalize_embedding(np.load(emb_path)),
                    "greeting": info.get("greeting", ""),
                }

    def add(self, name, embedding, greeting=""):
        self.known_dir.mkdir(parents=True, exist_ok=True)
        normalized = normalize_embedding(embedding)
        emb_path = self.known_dir / f"{safe_name(name)}.npy"
        np.save(emb_path, normalized)

        meta = {}
        if self.meta_path.exists():
            with self.meta_path.open("r", encoding="utf-8") as f:
                meta = json.load(f)

        meta[name] = {
            "embedding_file": str(emb_path),
            "greeting": greeting,
            "registered_at": datetime.now().isoformat(timespec="seconds"),
        }
        with self.meta_path.open("w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

        self.known[name] = {"embedding": normalized, "greeting": greeting}

    def match(self, embedding):
        best_name = None
        best_score = -1.0
        normalized = normalize_embedding(embedding)

        for name, info in self.known.items():
            score = cosine_similarity(normalized, info["embedding"])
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


class FaceDetector:
    def __init__(self, cascade_path=None, yunet_path=None, input_size=(640, 480)):
        self.cascade_path = Path(cascade_path) if cascade_path else None
        self.yunet_path = Path(yunet_path) if yunet_path else None
        self.input_size = tuple(int(v) for v in input_size)
        self.cascade = None
        self.yunet = None
        self.backend = "none"

        if self.yunet_path and cv2 is not None and hasattr(cv2, "FaceDetectorYN_create"):
            try:
                self.yunet = cv2.FaceDetectorYN_create(
                    str(self.yunet_path),
                    "",
                    self.input_size,
                    score_threshold=0.7,
                    nms_threshold=0.3,
                    top_k=5000,
                )
                self.backend = "opencv_yunet"
            except Exception as exc:  # noqa: BLE001 - fallback keeps node usable.
                LOG.warning("YuNet detector could not be loaded: %s", exc)
                self.yunet = None

        if self.yunet is None and self.cascade_path and cv2 is not None:
            self.cascade = cv2.CascadeClassifier(str(self.cascade_path))
            if self.cascade.empty():
                LOG.warning("Cascade file could not be loaded: %s", self.cascade_path)
                self.cascade = None
            else:
                self.backend = "opencv_cascade"

    @property
    def available(self):
        return self.yunet is not None or self.cascade is not None

    def detect(self, image):
        if cv2 is None:
            raise RuntimeError("OpenCV is not available")
        if self.yunet is not None:
            height, width = image.shape[:2]
            if (width, height) != self.input_size:
                self.yunet.setInputSize((width, height))
                self.input_size = (width, height)
            _, faces = self.yunet.detect(image)
            if faces is None:
                return []
            results = []
            for face in faces:
                x, y, w, h = face[:4]
                results.append(
                    {
                        "box": [int(x), int(y), int(x + w), int(y + h)],
                        "confidence": float(face[-1]),
                        "raw": face.astype(np.float32),
                    }
                )
            return results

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
    def __init__(self, device, width=640, height=480, fps=15):
        self.device = device
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self._cap = None
        self._lock = threading.Lock()

    def open(self):
        if cv2 is None:
            raise RuntimeError("OpenCV is not available")
        if self._cap is not None and self._cap.isOpened():
            return self._cap

        api = cv2.CAP_V4L2 if hasattr(cv2, "CAP_V4L2") else 0
        self._cap = cv2.VideoCapture(self.device, api)
        if self.width:
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        if self.height:
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        if self.fps:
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
            return frame

    def release(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None


def encode_jpeg(image, quality=85):
    if cv2 is None:
        raise RuntimeError("OpenCV is not available")
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    if not ok:
        raise RuntimeError("Failed to encode JPEG")
    return encoded.tobytes()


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


def save_unknown_face(data_dir, image, face):
    unknown_dir = Path(data_dir) / "unknown_visitors"
    unknown_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = unknown_dir / f"{stamp}.jpg"
    if cv2 is not None:
        cv2.imwrite(str(path), crop_face(image, face["box"]))
    return str(path)


def recognize_image(image, detector, recognizer, store, data_dir):
    faces = detector.detect(image)
    results = []
    for face in faces:
        match = store.match(recognizer.extract(image, face))
        match["box"] = face["box"]
        match["detector_confidence"] = face.get("confidence", 0.0)
        if not match["is_known"]:
            match["photo_saved"] = save_unknown_face(data_dir, image, face)
        results.append(match)
    return {"faces": len(faces), "recognized": results}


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
    def __init__(self, camera, detector, recognizer, store, data_dir, webhook_url, token="", interval=1.0):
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

    def run(self):
        LOG.info("Camera polling started")
        while True:
            try:
                frame = self.camera.read()
                result = recognize_image(frame, self.detector, self.recognizer, self.store, self.data_dir)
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


def make_handler(camera, detector, recognizer, store, data_dir):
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

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/api/health":
                self.send_json(
                    {
                        "status": "ok",
                        "camera_device": str(camera.device),
                        "known_faces": len(store.known),
                        "detector": {
                            "backend": detector.backend,
                            "available": detector.available,
                            "cascade_path": str(detector.cascade_path) if detector.cascade_path else None,
                            "yunet_path": str(detector.yunet_path) if detector.yunet_path else None,
                        },
                        "recognizer_backend": recognizer.backend,
                        "recognizer_model": str(recognizer.model_path) if recognizer.model_path else None,
                    }
                )
                return

            if parsed.path == "/api/snapshot":
                try:
                    frame = camera.read()
                    body = encode_jpeg(frame)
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

            if parsed.path == "/api/recognize":
                try:
                    image_bytes, _ = parse_image_upload(self.headers, body)
                    image = decode_image(image_bytes)
                    self.send_json(recognize_image(image, detector, recognizer, store, data_dir))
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
                    faces = detector.detect(image)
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
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    parser.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR))
    parser.add_argument("--cascade", default=os.environ.get("FACE_CASCADE", ""))
    parser.add_argument("--yunet-model", default=os.environ.get("YUNET_MODEL", ""))
    parser.add_argument("--sface-model", default=os.environ.get("SFACE_MODEL", ""))
    parser.add_argument("--similarity-threshold", type=float, default=float(os.environ.get("SIMILARITY_THRESHOLD", "0.45")))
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

    camera = CameraReader(parse_camera_device(args.camera), args.width, args.height, args.fps)
    detector = FaceDetector(cascade_path, yunet_path, input_size=(args.width, args.height))
    recognizer = FaceRecognizer(sface_path)
    store = FaceStore(data_dir, args.similarity_threshold)

    if args.probe:
        probe(camera, detector, recognizer, store, data_dir, args.snapshot)
        return 0

    if args.poll:
        if not args.ha_webhook:
            LOG.warning("FACE_POLL is enabled but HA_WEBHOOK is empty")
        FacePoller(camera, detector, recognizer, store, data_dir, args.ha_webhook, args.ha_token, args.poll_interval).start()

    handler = make_handler(camera, detector, recognizer, store, data_dir)
    server = ThreadingHTTPServer((args.host, args.port), handler)
    LOG.info("Serving SmartLab face node on %s:%s camera=%s", args.host, args.port, args.camera)
    try:
        server.serve_forever()
    finally:
        camera.release()

    return 0


if __name__ == "__main__":
    sys.exit(main())

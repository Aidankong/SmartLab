import importlib.util
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np


MODULE_PATH = Path(__file__).resolve().parents[1] / "smartlab_face_node.py"


def load_module():
    spec = importlib.util.spec_from_file_location("smartlab_face_node", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeCamera:
    device = "/dev/fake"
    rotate = 0

    def read(self):
        return np.zeros((20, 20, 3), dtype=np.uint8)


class FakeDetector:
    backend = "fake"
    available = True
    cascade_path = None
    yunet_path = None

    def detect(self, _image):
        return [{"box": [0, 0, 80, 80], "confidence": 0.9}]


class RecordingDetector:
    backend = "recording"
    available = True
    cascade_path = None
    yunet_path = None

    def __init__(self, faces_by_call):
        self.faces_by_call = list(faces_by_call)
        self.calls = []
        self.input_sizes = []

    def detect(self, image, input_size=None):
        self.calls.append(image.shape)
        self.input_sizes.append(input_size)
        if not self.faces_by_call:
            return []
        return self.faces_by_call.pop(0)


class MixedQualityDetector(FakeDetector):
    def detect(self, _image):
        return [
            {"box": [0, 0, 80, 80], "confidence": 0.60},
            {"box": [10, 10, 28, 80], "confidence": 0.95},
            {"box": [20, 20, 90, 95], "confidence": 0.96},
        ]


class FakeRecognizer:
    backend = "fake"
    model_path = None

    def extract(self, _image, _face):
        return np.array([1.0, 0.0], dtype=np.float32)


class FakeCapture:
    def __init__(self, device, api):
        self.device = device
        self.api = api
        self.props = []

    def isOpened(self):
        return True

    def set(self, prop, value):
        self.props.append((prop, value))

    def read(self):
        return True, np.zeros((10, 10, 3), dtype=np.uint8)

    def release(self):
        pass


class FakeCv2ForCamera:
    CAP_V4L2 = 200
    CAP_GSTREAMER = 1800
    CAP_PROP_FRAME_WIDTH = 3
    CAP_PROP_FRAME_HEIGHT = 4
    CAP_PROP_FPS = 5
    ROTATE_90_CLOCKWISE = 90
    ROTATE_180 = 180
    ROTATE_90_COUNTERCLOCKWISE = 270

    def __init__(self):
        self.calls = []
        self.rotate_calls = []

    def VideoCapture(self, device, api):
        capture = FakeCapture(device, api)
        self.calls.append(capture)
        return capture

    def rotate(self, image, flag):
        self.rotate_calls.append((image.shape, flag))
        if flag in {self.ROTATE_90_CLOCKWISE, self.ROTATE_90_COUNTERCLOCKWISE}:
            return np.zeros((image.shape[1], image.shape[0], image.shape[2]), dtype=image.dtype)
        return np.zeros_like(image)


class FakeCv2ForDetector:
    INTER_AREA = 3

    def __init__(self):
        self.resize_calls = []

    def resize(self, image, size, interpolation=None):
        self.resize_calls.append((image.shape, size, interpolation))
        width, height = size
        return np.zeros((height, width, image.shape[2]), dtype=image.dtype)


def fake_yunet_face(values=None):
    return np.array(
        values
        or [
            10.0,
            100.0,
            100.0,
            80.0,
            15.0,
            105.0,
            95.0,
            105.0,
            55.0,
            140.0,
            30.0,
            170.0,
            85.0,
            170.0,
            0.93,
        ],
        dtype=np.float32,
    )


class FakeYuNet:
    def __init__(self, face=None):
        self.input_sizes = []
        self.detect_shapes = []
        self.face = fake_yunet_face(face)

    def setInputSize(self, size):
        self.input_sizes.append(size)

    def detect(self, image):
        self.detect_shapes.append(image.shape)
        return 1, np.array([self.face], dtype=np.float32)


class FailingYuNet(FakeYuNet):
    def detect(self, image):
        self.detect_shapes.append(image.shape)
        raise RuntimeError("dnn backend failed")


class FakeCascade:
    def __init__(self):
        self.calls = []

    def empty(self):
        return False

    def detectMultiScale(self, gray, scaleFactor, minNeighbors, minSize):
        self.calls.append((gray.shape, scaleFactor, minNeighbors, minSize))
        return [(4, 5, 20, 24)]


class FakeCv2ForDetectorFallback(FakeCv2ForDetector):
    COLOR_BGR2GRAY = 6

    def cvtColor(self, image, code):
        return np.zeros(image.shape[:2], dtype=np.uint8)


class FakeCv2ForDetectorInit(FakeCv2ForDetectorFallback):
    def __init__(self):
        super().__init__()
        self.cascade_paths = []

    def FaceDetectorYN_create(self, *args, **kwargs):
        return FakeYuNet()

    def CascadeClassifier(self, path):
        self.cascade_paths.append(path)
        return FakeCascade()


class FakeCv2ForTimestamp:
    IMWRITE_JPEG_QUALITY = 1
    IMREAD_COLOR = 2
    FONT_HERSHEY_SIMPLEX = 2
    LINE_AA = 3

    def __init__(self):
        self.rectangles = []
        self.texts = []
        self.encoded = []
        self.decoded_image = np.zeros((120, 240, 3), dtype=np.uint8)

    def getTextSize(self, text, font, scale, thickness):
        return (max(1, int(len(text) * 18 * scale)), max(1, int(28 * scale))), max(1, int(6 * scale))

    def rectangle(self, image, pt1, pt2, color, thickness):
        self.rectangles.append((pt1, pt2, color, thickness))

    def putText(self, image, text, org, font, scale, color, thickness, line_type):
        self.texts.append((text, org, font, scale, color, thickness, line_type))

    def imdecode(self, data, flags):
        return self.decoded_image.copy()

    def imencode(self, ext, image, params):
        self.encoded.append((ext, image.copy(), params))
        return True, np.array([1, 2, 3], dtype=np.uint8)


class FaceHttpServer:
    def __init__(self, node, store, data_dir, camera=None, env_path=None):
        self.camera = camera or FakeCamera()
        if env_path is None:
            handler = node.make_handler(self.camera, FakeDetector(), FakeRecognizer(), store, data_dir)
        else:
            handler = node.make_handler(
                self.camera,
                FakeDetector(),
                FakeRecognizer(),
                store,
                data_dir,
                env_path=env_path,
            )
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return f"http://127.0.0.1:{self.server.server_port}"

    def __exit__(self, exc_type, exc, tb):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def http_json(url, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


class SmartLabFaceNodeTests(unittest.TestCase):
    def setUp(self):
        self._announcement_config_dir = tempfile.TemporaryDirectory()
        self._original_announcement_config = os.environ.get("SMARTLAB_ANNOUNCEMENTS_CONFIG")
        self.announcement_config_path = Path(self._announcement_config_dir.name) / "announcements.json"
        os.environ["SMARTLAB_ANNOUNCEMENTS_CONFIG"] = str(self.announcement_config_path)

    def tearDown(self):
        if self._original_announcement_config is None:
            os.environ.pop("SMARTLAB_ANNOUNCEMENTS_CONFIG", None)
        else:
            os.environ["SMARTLAB_ANNOUNCEMENTS_CONFIG"] = self._original_announcement_config
        self._announcement_config_dir.cleanup()

    def test_parse_camera_device_accepts_index_or_device_path(self):
        node = load_module()

        self.assertEqual(node.parse_camera_device("0"), 0)
        self.assertEqual(node.parse_camera_device(" 2 "), 2)
        self.assertEqual(node.parse_camera_device("/dev/video52"), "/dev/video52")

    def test_detector_size_defaults_independently_from_camera_size(self):
        node = load_module()
        args = node.build_arg_parser().parse_args(["--width", "1280", "--height", "720"])

        self.assertEqual((args.width, args.height), (1280, 720))
        self.assertEqual((args.detector_width, args.detector_height), (640, 480))

    def test_camera_rotation_argument_defaults_to_zero(self):
        node = load_module()
        args = node.build_arg_parser().parse_args([])

        self.assertEqual(args.rotate, 0)

    def test_face_store_persists_and_matches_registered_embeddings(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            store = node.FaceStore(Path(tmp), threshold=0.75)
            store.add("aidan", np.array([1.0, 0.0, 0.0], dtype=np.float32), "hello")

            reloaded = node.FaceStore(Path(tmp), threshold=0.75)
            match = reloaded.match(np.array([0.95, 0.05, 0.0], dtype=np.float32))

            self.assertEqual(match["name"], "aidan")
            self.assertTrue(match["is_known"])
            self.assertEqual(match["greeting"], "hello")
            self.assertGreater(match["confidence"], 0.75)

    def test_face_store_persists_multiple_samples_per_person(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            store = node.FaceStore(Path(tmp), threshold=0.75)
            store.add_sample("aidan", np.array([1.0, 0.0, 0.0], dtype=np.float32), "hello", sample_id="front")
            store.add_sample("aidan", np.array([0.0, 1.0, 0.0], dtype=np.float32), "hello", sample_id="side")

            reloaded = node.FaceStore(Path(tmp), threshold=0.75)
            front = reloaded.match(np.array([0.95, 0.05, 0.0], dtype=np.float32))
            side = reloaded.match(np.array([0.05, 0.95, 0.0], dtype=np.float32))
            people = reloaded.people_summary()

        self.assertEqual(front["name"], "aidan")
        self.assertEqual(side["name"], "aidan")
        self.assertEqual(people[0]["name"], "aidan")
        self.assertEqual(people[0]["sample_count"], 2)

    def test_face_store_loads_legacy_single_embedding_meta(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            known_dir = root / "known_faces"
            known_dir.mkdir()
            emb_path = known_dir / "aidan.npy"
            np.save(emb_path, node.normalize_embedding(np.array([1.0, 0.0], dtype=np.float32)))
            (known_dir / "faces_meta.json").write_text(
                '{"aidan":{"embedding_file":"' + str(emb_path).replace("\\", "\\\\") + '","greeting":"hello"}}',
                encoding="utf-8",
            )

            store = node.FaceStore(root, threshold=0.75)
            match = store.match(np.array([0.9, 0.1], dtype=np.float32))

        self.assertTrue(match["is_known"])
        self.assertEqual(match["name"], "aidan")
        self.assertEqual(match["greeting"], "hello")

    def test_face_store_reports_unknown_for_empty_or_low_score_matches(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            store = node.FaceStore(Path(tmp), threshold=0.9)
            no_faces = store.match(np.array([1.0, 0.0], dtype=np.float32))
            self.assertFalse(no_faces["is_known"])
            self.assertEqual(no_faces["name"], "unknown")

            store.add("aidan", np.array([1.0, 0.0], dtype=np.float32), "")
            low_score = store.match(np.array([0.0, 1.0], dtype=np.float32))
            self.assertFalse(low_score["is_known"])
            self.assertEqual(low_score["name"], "unknown")

    def test_face_store_updates_person_greeting_without_adding_sample(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            store.add_sample("aidan", np.array([1.0, 0.0], dtype=np.float32), "", sample_id="front")

            result = store.set_person_greeting("aidan", "欢迎回来，实验室已准备好")
            reloaded = node.FaceStore(data_dir, threshold=0.75)
            match = reloaded.match(np.array([0.95, 0.05], dtype=np.float32))
            people = reloaded.people_summary()

        self.assertTrue(result["ok"])
        self.assertEqual(match["greeting"], "欢迎回来，实验室已准备好")
        self.assertEqual(people[0]["greeting"], "欢迎回来，实验室已准备好")
        self.assertEqual(people[0]["sample_count"], 1)

    def test_recognize_image_adds_default_known_spoken_text(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            store.add_sample("aidan", np.array([1.0, 0.0], dtype=np.float32), "", sample_id="front")
            node.FaceAnnouncementConfig(data_dir).save({"known_spoken_text": "欢迎回来"})

            result = node.recognize_image(np.zeros((20, 20, 3), dtype=np.uint8), FakeDetector(), FakeRecognizer(), store, data_dir)
            person = result["recognized"][0]

        self.assertEqual(person["kind"], "face_known")
        self.assertTrue(person["announce"])
        self.assertEqual(person["spoken_text"], "欢迎回来")
        self.assertEqual(person["greeting"], "")

    def test_recognize_image_can_disable_unknown_spoken_text(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            node.FaceAnnouncementConfig(data_dir).save({"unknown_spoken_enabled": False, "unknown_spoken_text": "注意，检测到陌生人"})

            result = node.recognize_image(np.zeros((20, 20, 3), dtype=np.uint8), FakeDetector(), FakeRecognizer(), store, data_dir)
            person = result["recognized"][0]

        self.assertEqual(person["kind"], "face_unknown")
        self.assertFalse(person["announce"])
        self.assertEqual(person["spoken_text"], "")
        self.assertEqual(person["message"], "注意，检测到陌生人")

    def test_roi_planner_detects_static_roi_and_maps_face_to_source(self):
        node = load_module()
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        face = {
            "box": [10, 5, 30, 25],
            "confidence": 0.91,
            "raw": np.array([10, 5, 20, 20, 12, 8, 28, 8, 20, 16, 14, 23, 26, 23, 0.91], dtype=np.float32),
        }
        detector = RecordingDetector([[face]])
        planner = node.FaceRoiPlanner(enabled=True, static_roi=[0.25, 0.2, 0.75, 0.8])

        faces, meta = planner.detect(image, detector)

        self.assertEqual(detector.calls, [(60, 100, 3)])
        self.assertEqual(meta["mode"], "roi")
        self.assertEqual(meta["source"], "static")
        self.assertEqual(meta["roi"], [50, 20, 150, 80])
        self.assertEqual(faces[0]["box"], [60, 25, 80, 45])
        np.testing.assert_allclose(
            faces[0]["raw"][:14],
            np.array([60, 25, 20, 20, 62, 28, 78, 28, 70, 36, 64, 43, 76, 43], dtype=np.float32),
        )

    def test_roi_planner_uses_smaller_detector_input_for_roi_candidates(self):
        node = load_module()
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        detector = RecordingDetector([[{"box": [10, 5, 30, 25], "confidence": 0.91}]])
        planner = node.FaceRoiPlanner(
            enabled=True,
            static_roi=[0.25, 0.2, 0.75, 0.8],
            roi_input_size=(320, 480),
        )

        planner.detect(image, detector)

        self.assertEqual(detector.input_sizes, [(320, 480)])

    def test_roi_planner_falls_back_to_full_frame_when_roi_has_no_face(self):
        node = load_module()
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        detector = RecordingDetector(
            [
                [],
                [{"box": [90, 40, 120, 80], "confidence": 0.92}],
            ]
        )
        planner = node.FaceRoiPlanner(enabled=True, static_roi=[0.25, 0.2, 0.75, 0.8])

        faces, meta = planner.detect(image, detector)

        self.assertEqual(detector.calls, [(60, 100, 3), (100, 200, 3)])
        self.assertEqual(meta["mode"], "full_frame")
        self.assertEqual(meta["candidates"], 2)
        self.assertEqual(faces[0]["box"], [90, 40, 120, 80])

    def test_recognize_image_reports_roi_detection_metadata(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            detector = RecordingDetector([[{"box": [10, 5, 70, 55], "confidence": 0.93}]])
            planner = node.FaceRoiPlanner(enabled=True, static_roi=[0.25, 0.2, 0.75, 0.8])

            result = node.recognize_image(
                np.zeros((100, 200, 3), dtype=np.uint8),
                detector,
                FakeRecognizer(),
                store,
                data_dir,
                roi_planner=planner,
            )

        self.assertEqual(result["detection"]["mode"], "roi")
        self.assertEqual(result["detection"]["source"], "static")
        self.assertEqual(result["recognized"][0]["box"], [60, 25, 120, 75])

    def test_recognize_image_falls_back_when_roi_faces_fail_quality_gate(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            detector = RecordingDetector(
                [
                    [{"box": [10, 5, 15, 10], "confidence": 0.93}],
                    [{"box": [90, 40, 150, 105], "confidence": 0.94}],
                ]
            )
            planner = node.FaceRoiPlanner(enabled=True, static_roi=[0.25, 0.2, 0.75, 0.8])

            result = node.recognize_image(
                np.zeros((100, 200, 3), dtype=np.uint8),
                detector,
                FakeRecognizer(),
                store,
                data_dir,
                roi_planner=planner,
            )

        self.assertEqual(detector.calls, [(60, 100, 3), (100, 200, 3)])
        self.assertEqual(result["detection"]["mode"], "full_frame")
        self.assertEqual(result["detection"]["source"], "quality_fallback")
        self.assertEqual(result["recognized"][0]["box"], [90, 40, 150, 105])

    def test_announcement_config_prefers_etc_schema_and_keeps_legacy_keys(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            etc_path = root / "announcements.json"
            etc_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "default_known_text": "欢迎回来",
                        "stranger_enabled": False,
                        "stranger_text": "检测到陌生人",
                        "people": {
                            "Aidan": {
                                "enabled": True,
                                "text": "欢迎回来，Aidan",
                            }
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            config = node.FaceAnnouncementConfig(data_dir, config_path=etc_path).load()

        self.assertEqual(config["known_spoken_text"], "欢迎回来")
        self.assertFalse(config["unknown_spoken_enabled"])
        self.assertEqual(config["people"]["Aidan"]["text"], "欢迎回来，Aidan")

    def test_announcement_config_falls_back_to_legacy_when_primary_is_corrupt(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            data_dir.mkdir()
            primary_path = root / "announcements.json"
            primary_path.write_text("{not valid json", encoding="utf-8")
            (data_dir / "announcement_config.json").write_text(
                json.dumps(
                    {
                        "known_spoken_text": "legacy known",
                        "unknown_spoken_enabled": False,
                        "unknown_spoken_text": "legacy unknown",
                    }
                ),
                encoding="utf-8",
            )

            config = node.FaceAnnouncementConfig(data_dir, config_path=primary_path).load()

        self.assertEqual(config["known_spoken_text"], "legacy known")
        self.assertFalse(config["unknown_spoken_enabled"])
        self.assertEqual(config["unknown_spoken_text"], "legacy unknown")

    def test_announcement_config_save_replaces_target_atomically(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            target_path = root / "announcements.json"
            calls = []
            original_replace = node.os.replace

            def fake_replace(source, target):
                calls.append((Path(source), Path(target)))
                self.assertEqual(Path(source).parent, target_path.parent)
                original_replace(source, target)

            node.os.replace = fake_replace
            try:
                result = node.FaceAnnouncementConfig(data_dir, config_path=target_path).save(
                    {
                        "known_spoken_text": "欢迎回来",
                        "unknown_spoken_enabled": False,
                        "unknown_spoken_text": "检测到陌生人",
                    }
                )
            finally:
                node.os.replace = original_replace

            payload = json.loads(target_path.read_text(encoding="utf-8"))
            leftovers = [path for path in target_path.parent.iterdir() if path.name != target_path.name]

        self.assertEqual(calls[0][1], target_path)
        self.assertEqual(payload["default_known_text"], "欢迎回来")
        self.assertFalse(payload["stranger_enabled"])
        self.assertEqual(payload["stranger_text"], "检测到陌生人")
        self.assertNotIn("known_spoken_text", payload)
        self.assertEqual(leftovers, [])
        self.assertFalse(result["unknown_spoken_enabled"])

    def test_announcement_config_path_uses_test_env_path(self):
        node = load_module()

        self.assertEqual(node.announcement_config_path(), self.announcement_config_path)

    def test_add_announcement_fields_uses_person_override_before_default(self):
        node = load_module()
        match = {"is_known": True, "name": "Aidan", "greeting": ""}
        config = {
            "known_spoken_text": "欢迎回来",
            "unknown_spoken_enabled": True,
            "unknown_spoken_text": "检测到陌生人",
            "people": {
                "Aidan": {
                    "enabled": True,
                    "text": "欢迎回来，Aidan",
                }
            },
        }

        result = node.add_announcement_fields(match, config)

        self.assertEqual(result["spoken_text"], "欢迎回来，Aidan")

    def test_face_quality_gate_rejects_low_confidence_and_tiny_boxes(self):
        node = load_module()

        image = np.full((120, 120, 3), 128, dtype=np.uint8)
        gate = node.FaceQualityGate(
            min_detector_confidence=0.85,
            min_face_width=40,
            min_face_height=40,
            min_brightness=0,
            max_brightness=255,
            min_blur_score=0,
        )

        low_confidence = gate.evaluate(image, {"box": [0, 0, 80, 80], "confidence": 0.60})
        tiny_face = gate.evaluate(image, {"box": [0, 0, 25, 80], "confidence": 0.95})
        accepted = gate.evaluate(image, {"box": [20, 20, 90, 95], "confidence": 0.96})

        self.assertFalse(low_confidence["accepted"])
        self.assertEqual(low_confidence["reason"], "detector_confidence")
        self.assertFalse(tiny_face["accepted"])
        self.assertEqual(tiny_face["reason"], "face_size")
        self.assertTrue(accepted["accepted"])

    def test_recognize_image_filters_low_quality_faces_before_saving_events(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            gate = node.FaceQualityGate(
                min_detector_confidence=0.85,
                min_face_width=40,
                min_face_height=40,
                min_brightness=0,
                max_brightness=255,
                min_blur_score=0,
            )

            result = node.recognize_image(
                np.full((120, 120, 3), 128, dtype=np.uint8),
                MixedQualityDetector(),
                FakeRecognizer(),
                store,
                data_dir,
                quality_gate=gate,
            )
            saved_events = node.FaceEventStore(data_dir).list_events(status="unknown", limit=10)

        self.assertEqual(result["faces"], 3)
        self.assertEqual(len(result["recognized"]), 1)
        self.assertEqual(len(result["filtered"]), 2)
        self.assertEqual([item["reason"] for item in result["filtered"]], ["detector_confidence", "face_size"])
        self.assertEqual(len(saved_events), 1)

    def test_find_cascade_path_prefers_env_then_models_dir(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_path = root / "custom.xml"
            model_path = root / "models" / "haarcascade_frontalface_default.xml"
            model_path.parent.mkdir()
            env_path.write_text("<opencv_storage />", encoding="utf-8")
            model_path.write_text("<opencv_storage />", encoding="utf-8")

            self.assertEqual(node.find_cascade_path(root / "models", str(env_path)), env_path)
            self.assertEqual(node.find_cascade_path(root / "models", ""), model_path)

    def test_find_cascade_path_uses_lbp_when_haar_is_missing(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            model_dir = Path(tmp) / "models"
            lbp_path = model_dir / "lbpcascade_frontalface.xml"
            model_dir.mkdir()
            lbp_path.write_text("<opencv_storage />", encoding="utf-8")

            self.assertEqual(node.find_cascade_path(model_dir, ""), lbp_path)

    def test_find_model_path_prefers_env_then_model_dir(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_path = root / "custom.onnx"
            model_path = root / "models" / "face.onnx"
            model_path.parent.mkdir()
            env_path.write_text("env", encoding="utf-8")
            model_path.write_text("model", encoding="utf-8")

            self.assertEqual(node.find_model_path(root / "models", str(env_path), "face.onnx"), env_path)
            self.assertEqual(node.find_model_path(root / "models", "", "face.onnx"), model_path)
            self.assertIsNone(node.find_model_path(root / "models", "", "missing.onnx"))

    def test_camera_reader_uses_gstreamer_for_prefixed_pipeline(self):
        node = load_module()
        fake_cv2 = FakeCv2ForCamera()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            reader = node.CameraReader("gst:v4l2src device=/dev/video-camera0 ! appsink", width=640, height=480, fps=15)
            reader.open()
        finally:
            node.cv2 = original_cv2

        self.assertEqual(fake_cv2.calls[0].device, "v4l2src device=/dev/video-camera0 ! appsink")
        self.assertEqual(fake_cv2.calls[0].api, fake_cv2.CAP_GSTREAMER)
        self.assertEqual(fake_cv2.calls[0].props, [])

    def test_camera_reader_keeps_v4l2_for_device_paths(self):
        node = load_module()
        fake_cv2 = FakeCv2ForCamera()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            reader = node.CameraReader("/dev/video0", width=640, height=480, fps=15)
            reader.open()
        finally:
            node.cv2 = original_cv2

        self.assertEqual(fake_cv2.calls[0].device, "/dev/video0")
        self.assertEqual(fake_cv2.calls[0].api, fake_cv2.CAP_V4L2)
        self.assertEqual(
            fake_cv2.calls[0].props,
            [(fake_cv2.CAP_PROP_FRAME_WIDTH, 640), (fake_cv2.CAP_PROP_FRAME_HEIGHT, 480), (fake_cv2.CAP_PROP_FPS, 15)],
        )

    def test_camera_reader_rotates_frames_when_configured(self):
        node = load_module()
        fake_cv2 = FakeCv2ForCamera()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            reader = node.CameraReader("/dev/video0", width=640, height=480, fps=15, rotate=90)
            frame = reader.read()
        finally:
            node.cv2 = original_cv2

        self.assertEqual(frame.shape, (10, 10, 3))
        self.assertEqual(fake_cv2.rotate_calls, [((10, 10, 3), fake_cv2.ROTATE_90_CLOCKWISE)])

    def test_encode_jpeg_can_overlay_timestamp_without_mutating_source_image(self):
        node = load_module()
        fake_cv2 = FakeCv2ForTimestamp()
        image = np.zeros((120, 240, 3), dtype=np.uint8)
        original = image.copy()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            body = node.encode_jpeg(image, timestamp="2026-05-29T14:32:15")
        finally:
            node.cv2 = original_cv2

        self.assertEqual(body, b"\x01\x02\x03")
        self.assertEqual(fake_cv2.texts[0][0], "2026-05-29 14:32:15")
        self.assertTrue(fake_cv2.rectangles)
        np.testing.assert_array_equal(image, original)

    def test_timestamp_overlay_fits_small_thumbnail_width(self):
        node = load_module()
        fake_cv2 = FakeCv2ForTimestamp()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            node.encode_jpeg(np.zeros((160, 160, 3), dtype=np.uint8), timestamp="2026-05-29T14:32:15")
        finally:
            node.cv2 = original_cv2

        _pt1, pt2, _color, _thickness = fake_cv2.rectangles[0]
        self.assertLessEqual(pt2[0], 160)

    def test_timestamp_jpeg_bytes_overlays_event_timestamp(self):
        node = load_module()
        fake_cv2 = FakeCv2ForTimestamp()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            body = node.timestamp_jpeg_bytes(b"raw-jpeg", "2026-05-29T14:32:15")
        finally:
            node.cv2 = original_cv2

        self.assertEqual(body, b"\x01\x02\x03")
        self.assertEqual(fake_cv2.texts[0][0], "2026-05-29 14:32:15")

    def test_snapshot_route_overlays_timestamp(self):
        node = load_module()
        fake_cv2 = FakeCv2ForTimestamp()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            with tempfile.TemporaryDirectory() as tmp:
                data_dir = Path(tmp)
                store = node.FaceStore(data_dir, threshold=0.75)
                with FaceHttpServer(node, store, data_dir) as base_url:
                    with urllib.request.urlopen(f"{base_url}/api/snapshot", timeout=5) as response:
                        body = response.read()
        finally:
            node.cv2 = original_cv2

        self.assertEqual(body, b"\x01\x02\x03")
        self.assertEqual(len(fake_cv2.texts[0][0]), 19)

    def test_camera_config_routes_apply_rotation_and_persist_env(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            env_path = data_dir / "face.env"
            env_path.write_text('CAMERA_DEVICE="/dev/video52"\nCAMERA_ROTATE="180"\nFACE_POLL="1"\n', encoding="utf-8")
            store = node.FaceStore(data_dir, threshold=0.75)
            camera = FakeCamera()
            camera.rotate = 180

            with FaceHttpServer(node, store, data_dir, camera=camera, env_path=env_path) as base_url:
                before = http_json(f"{base_url}/api/camera/config")
                changed = http_json(f"{base_url}/api/camera/config", {"rotate": 90})
                after = http_json(f"{base_url}/api/camera/config")
                health = http_json(f"{base_url}/api/health")
            env_text = env_path.read_text(encoding="utf-8")

        self.assertTrue(before["ok"])
        self.assertEqual(before["rotate"], 180)
        self.assertEqual(before["allowed_rotations"], [0, 90, 180, 270])
        self.assertTrue(changed["ok"])
        self.assertEqual(changed["rotate"], 90)
        self.assertTrue(changed["persisted"])
        self.assertEqual(after["rotate"], 90)
        self.assertEqual(health["camera_rotate"], 90)
        self.assertEqual(camera.rotate, 90)
        self.assertIn('CAMERA_DEVICE="/dev/video52"', env_text)
        self.assertIn('CAMERA_ROTATE="90"', env_text)
        self.assertIn('FACE_POLL="1"', env_text)

    def test_camera_config_rejects_invalid_rotation_without_changing_camera_or_env(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            env_path = data_dir / "face.env"
            env_path.write_text('CAMERA_ROTATE="180"\n', encoding="utf-8")
            store = node.FaceStore(data_dir, threshold=0.75)
            camera = FakeCamera()
            camera.rotate = 180

            with FaceHttpServer(node, store, data_dir, camera=camera, env_path=env_path) as base_url:
                with self.assertRaises(urllib.error.HTTPError) as raised:
                    http_json(f"{base_url}/api/camera/config", {"rotate": 45})
                error = json.loads(raised.exception.read().decode("utf-8"))
            env_text = env_path.read_text(encoding="utf-8")

        self.assertEqual(raised.exception.code, 400)
        self.assertIn("camera rotation", error["error"])
        self.assertEqual(camera.rotate, 180)
        self.assertEqual(env_text, 'CAMERA_ROTATE="180"\n')

    def test_yunet_detector_letterboxes_to_fixed_input_and_scales_faces_back(self):
        node = load_module()
        fake_cv2 = FakeCv2ForDetector()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            detector = node.FaceDetector(input_size=(640, 480))
            detector.yunet = FakeYuNet()
            image = np.zeros((720, 1280, 3), dtype=np.uint8)

            faces = detector.detect(image)
        finally:
            node.cv2 = original_cv2

        self.assertEqual(fake_cv2.resize_calls, [((720, 1280, 3), (640, 360), fake_cv2.INTER_AREA)])
        self.assertEqual(detector.yunet.input_sizes, [(640, 480)])
        self.assertEqual(detector.yunet.detect_shapes, [(480, 640, 3)])
        self.assertEqual(faces[0]["box"], [20, 80, 220, 240])
        np.testing.assert_allclose(
            faces[0]["raw"][:14],
            np.array([20, 80, 200, 160, 30, 90, 190, 90, 110, 160, 60, 220, 170, 220], dtype=np.float32),
        )
        self.assertAlmostEqual(faces[0]["confidence"], 0.93, places=2)

    def test_yunet_detector_letterboxes_portrait_input_without_squashing(self):
        node = load_module()
        fake_cv2 = FakeCv2ForDetector()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            detector = node.FaceDetector(input_size=(640, 480))
            detector.yunet = FakeYuNet(
                [
                    200.0,
                    100.0,
                    80.0,
                    100.0,
                    215.0,
                    125.0,
                    265.0,
                    125.0,
                    240.0,
                    160.0,
                    220.0,
                    190.0,
                    260.0,
                    190.0,
                    0.91,
                ]
            )
            image = np.zeros((1280, 720, 3), dtype=np.uint8)

            faces = detector.detect(image)
        finally:
            node.cv2 = original_cv2

        self.assertEqual(fake_cv2.resize_calls, [((1280, 720, 3), (270, 480), fake_cv2.INTER_AREA)])
        self.assertEqual(detector.yunet.input_sizes, [(640, 480)])
        self.assertEqual(detector.yunet.detect_shapes, [(480, 640, 3)])
        self.assertEqual(faces[0]["box"], [40, 266, 253, 533])
        np.testing.assert_allclose(
            faces[0]["raw"][:14],
            np.array(
                [
                    40.0,
                    266.6667,
                    213.3333,
                    266.6667,
                    80.0,
                    333.3333,
                    213.3333,
                    333.3333,
                    146.6667,
                    426.6667,
                    93.3333,
                    506.6667,
                    200.0,
                    506.6667,
                ],
                dtype=np.float32,
            ),
            rtol=1e-4,
        )
        self.assertAlmostEqual(faces[0]["confidence"], 0.91, places=2)

    def test_yunet_detector_can_override_input_size_per_call(self):
        node = load_module()
        fake_cv2 = FakeCv2ForDetector()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            detector = node.FaceDetector(input_size=(640, 480))
            detector.yunet = FakeYuNet()
            image = np.zeros((720, 1280, 3), dtype=np.uint8)

            faces = detector.detect(image, input_size=(320, 240))
        finally:
            node.cv2 = original_cv2

        self.assertEqual(fake_cv2.resize_calls, [((720, 1280, 3), (320, 180), fake_cv2.INTER_AREA)])
        self.assertEqual(detector.yunet.input_sizes, [(320, 240)])
        self.assertEqual(detector.yunet.detect_shapes, [(240, 320, 3)])
        self.assertEqual(faces[0]["box"], [40, 280, 440, 600])

    def test_yunet_runtime_error_falls_back_to_cascade_detector(self):
        node = load_module()
        fake_cv2 = FakeCv2ForDetectorFallback()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            detector = node.FaceDetector(input_size=(640, 480))
            detector.yunet = FailingYuNet()
            detector.cascade = FakeCascade()

            faces = detector.detect(np.zeros((720, 1280, 3), dtype=np.uint8))
        finally:
            node.cv2 = original_cv2

        self.assertEqual(faces, [{"box": [4, 5, 24, 29], "confidence": 0.9}])
        self.assertIsNone(detector.yunet)
        self.assertEqual(detector.backend, "opencv_cascade")

    def test_detector_preloads_cascade_even_when_yunet_loads(self):
        node = load_module()
        fake_cv2 = FakeCv2ForDetectorInit()
        original_cv2 = node.cv2
        node.cv2 = fake_cv2
        try:
            detector = node.FaceDetector(cascade_path="fallback.xml", yunet_path="yunet.onnx", input_size=(640, 480))
        finally:
            node.cv2 = original_cv2

        self.assertIsNotNone(detector.yunet)
        self.assertIsNotNone(detector.cascade)
        self.assertEqual(detector.backend, "opencv_yunet")
        self.assertEqual(fake_cv2.cascade_paths, ["fallback.xml"])

    def test_face_event_store_lists_and_updates_annotation_status(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            events = node.FaceEventStore(data_dir)
            event = events.add_event(
                image=None,
                face={"box": [0, 0, 10, 10], "confidence": 0.8},
                embedding=np.array([1.0, 0.0], dtype=np.float32),
                match={"name": "unknown", "confidence": -1.0, "is_known": False, "greeting": ""},
                source="test",
                event_id="event-1",
            )

            listed = events.list_events(status="unknown")
            result = node.apply_face_annotations(
                events,
                store,
                [{"event_id": "event-1", "action": "assign_existing", "person": "aidan"}],
            )
            updated = events.get_event("event-1")
            match = store.match(np.array([0.95, 0.05], dtype=np.float32))

        self.assertEqual(event["event_id"], "event-1")
        self.assertEqual(listed[0]["event_id"], "event-1")
        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["status"], "applied")
        self.assertEqual(updated["classification"], "corrected")
        self.assertEqual(updated["name"], "aidan")
        self.assertTrue(match["is_known"])
        self.assertEqual(match["name"], "aidan")

    def test_face_event_store_keep_unknown_and_delete_do_not_add_samples(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            events = node.FaceEventStore(data_dir)
            events.add_event(
                image=None,
                face={"box": [0, 0, 10, 10], "confidence": 0.8},
                embedding=np.array([1.0, 0.0], dtype=np.float32),
                match={"name": "unknown", "confidence": -1.0, "is_known": False, "greeting": ""},
                source="test",
                event_id="event-keep",
            )
            events.add_event(
                image=None,
                face={"box": [0, 0, 10, 10], "confidence": 0.8},
                embedding=np.array([0.0, 1.0], dtype=np.float32),
                match={"name": "unknown", "confidence": -1.0, "is_known": False, "greeting": ""},
                source="test",
                event_id="event-delete",
            )

            result = node.apply_face_annotations(
                events,
                store,
                [
                    {"event_id": "event-keep", "action": "keep_unknown"},
                    {"event_id": "event-delete", "action": "delete_event"},
                ],
            )

            self.assertTrue(result["ok"])
            self.assertEqual(events.get_event("event-keep")["classification"], "ignored")
            self.assertEqual(events.get_event("event-delete")["classification"], "deleted")
            self.assertEqual(store.people_summary(), [])

    def test_face_event_store_mark_false_positive_does_not_add_samples(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            events = node.FaceEventStore(data_dir)
            events.add_event(
                image=None,
                face={"box": [0, 0, 10, 10], "confidence": 0.8},
                embedding=np.array([1.0, 0.0], dtype=np.float32),
                match={"name": "unknown", "confidence": -1.0, "is_known": False, "greeting": ""},
                source="test",
                event_id="event-false",
            )

            preview = node.preview_face_annotations(events, [{"event_id": "event-false", "action": "mark_false_positive"}])
            result = node.apply_face_annotations(events, store, [{"event_id": "event-false", "action": "mark_false_positive"}])

            self.assertTrue(preview["ok"])
            self.assertTrue(result["ok"])
            self.assertEqual(events.get_event("event-false")["classification"], "false_positive")
            self.assertEqual(store.people_summary(), [])

    def test_face_http_management_routes_list_events_people_and_health(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            store.add_sample("aidan", np.array([1.0, 0.0], dtype=np.float32), sample_id="front")
            events = node.FaceEventStore(data_dir)
            events.add_event(
                image=None,
                face={"box": [0, 0, 10, 10], "confidence": 0.8},
                embedding=np.array([0.0, 1.0], dtype=np.float32),
                match={"name": "unknown", "confidence": -1.0, "is_known": False, "greeting": ""},
                event_id="event-http",
            )

            with FaceHttpServer(node, store, data_dir) as base_url:
                listed = http_json(f"{base_url}/api/faces/events?status=unknown&limit=5")
                people = http_json(f"{base_url}/api/faces/people")
                health = http_json(f"{base_url}/api/health")

        self.assertEqual(listed["events"][0]["event_id"], "event-http")
        self.assertEqual(people["people"][0]["name"], "aidan")
        self.assertEqual(health["known_people"], 1)
        self.assertEqual(health["known_samples"], 1)
        self.assertEqual(health["face_db_schema_version"], 2)
        self.assertEqual(health["unknown_events"], 1)

    def test_face_http_annotation_apply_updates_event_and_keeps_partial_failures(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            events = node.FaceEventStore(data_dir)
            events.add_event(
                image=None,
                face={"box": [0, 0, 10, 10], "confidence": 0.8},
                embedding=np.array([1.0, 0.0], dtype=np.float32),
                match={"name": "unknown", "confidence": -1.0, "is_known": False, "greeting": ""},
                event_id="event-apply",
            )

            with FaceHttpServer(node, store, data_dir) as base_url:
                preview = http_json(
                    f"{base_url}/api/faces/annotations/preview",
                    {"items": [{"event_id": "event-apply", "action": "assign_existing", "person": "aidan"}]},
                )
                applied = http_json(
                    f"{base_url}/api/faces/annotations/apply",
                    {
                        "items": [
                            {"event_id": "event-apply", "action": "assign_existing", "person": "aidan"},
                            {"event_id": "missing", "action": "keep_unknown"},
                        ]
                    },
                )

            self.assertTrue(preview["items"][0]["ok"])
            self.assertFalse(applied["ok"])
            self.assertEqual(applied["results"][0]["status"], "applied")
            self.assertEqual(applied["results"][1]["status"], "failed")
            self.assertEqual(events.get_event("event-apply")["classification"], "corrected")
            self.assertEqual(store.people_summary()[0]["sample_count"], 1)

    def test_face_http_thumb_route_serves_image_bytes_and_missing_errors_as_json(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            events = node.FaceEventStore(data_dir)
            events.add_event(
                image=None,
                face={"box": [0, 0, 10, 10], "confidence": 0.8},
                embedding=np.array([1.0, 0.0], dtype=np.float32),
                match={"name": "unknown", "confidence": -1.0, "is_known": False, "greeting": ""},
                event_id="event-thumb",
            )
            thumb = data_dir / "thumb.jpg"
            thumb.write_bytes(b"fake-jpeg")
            events.update_event("event-thumb", {"thumb_path": str(thumb)})

            with FaceHttpServer(node, store, data_dir) as base_url:
                with urllib.request.urlopen(f"{base_url}/api/faces/events/event-thumb/thumb", timeout=5) as response:
                    image_bytes = response.read()
                    content_type = response.headers.get("Content-Type")
                with self.assertRaises(urllib.error.HTTPError) as raised:
                    urllib.request.urlopen(f"{base_url}/api/faces/events/missing/thumb", timeout=5)
                error = json.loads(raised.exception.read().decode("utf-8"))

        self.assertEqual(image_bytes, b"fake-jpeg")
        self.assertEqual(content_type, "image/jpeg")
        self.assertEqual(error["error"], "image not found")

    def test_face_http_announcement_config_and_person_greeting_routes(self):
        node = load_module()

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            store.add_sample("aidan", np.array([1.0, 0.0], dtype=np.float32), "", sample_id="front")

            with FaceHttpServer(node, store, data_dir) as base_url:
                defaults = http_json(f"{base_url}/api/faces/announcement-config")
                changed = http_json(
                    f"{base_url}/api/faces/announcement-config",
                    {
                        "known_spoken_text": "欢迎回来",
                        "unknown_spoken_enabled": False,
                        "unknown_spoken_text": "有人来了",
                    },
                )
                person = http_json(
                    f"{base_url}/api/faces/people/announcement",
                    {"person": "aidan", "greeting": "欢迎回来，实验室已准备好"},
                )
                people = http_json(f"{base_url}/api/faces/people")

        self.assertTrue(defaults["ok"])
        self.assertEqual(defaults["config"]["known_spoken_text"], "欢迎回来")
        self.assertTrue(changed["ok"])
        self.assertFalse(changed["config"]["unknown_spoken_enabled"])
        self.assertTrue(person["ok"])
        self.assertEqual(people["people"][0]["greeting"], "欢迎回来，实验室已准备好")

    def test_maintenance_http_status_and_voice_restart_proxy_to_smartlabctl(self):
        node = load_module()
        commands = []

        def fake_run(args, timeout=30):
            commands.append((args, timeout))
            if args == ["status", "--json"]:
                return {"ok": True, "wifi": {"ip": "192.168.50.50/24"}}
            if args == ["service", "restart", "voice", "--json"]:
                return {"ok": True, "restarted": {"voice": {"ok": True}}}
            raise AssertionError(args)

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            original = node.run_smartlabctl_json
            node.run_smartlabctl_json = fake_run
            try:
                with FaceHttpServer(node, store, data_dir) as base_url:
                    status = http_json(f"{base_url}/api/maintenance/status")
                    restarted = http_json(f"{base_url}/api/maintenance/service/restart", {"module": "voice"})
            finally:
                node.run_smartlabctl_json = original

        self.assertTrue(status["ok"])
        self.assertTrue(restarted["ok"])
        self.assertEqual(commands[0][0], ["status", "--json"])
        self.assertEqual(commands[1][0], ["service", "restart", "voice", "--json"])

    def test_maintenance_http_face_restart_is_scheduled_after_response(self):
        node = load_module()
        scheduled = []

        def fake_schedule(args):
            scheduled.append(args)

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = node.FaceStore(data_dir, threshold=0.75)
            original = node.schedule_smartlabctl
            node.schedule_smartlabctl = fake_schedule
            try:
                with FaceHttpServer(node, store, data_dir) as base_url:
                    payload = http_json(f"{base_url}/api/maintenance/service/restart", {"module": "face"})
            finally:
                node.schedule_smartlabctl = original

        self.assertTrue(payload["ok"])
        self.assertTrue(payload["scheduled"])
        self.assertEqual(scheduled, [["service", "restart", "face", "--json"]])


if __name__ == "__main__":
    unittest.main()

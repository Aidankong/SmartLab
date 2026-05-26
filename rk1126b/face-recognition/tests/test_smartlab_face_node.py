import importlib.util
import tempfile
import unittest
from pathlib import Path

import numpy as np


MODULE_PATH = Path(__file__).resolve().parents[1] / "smartlab_face_node.py"


def load_module():
    spec = importlib.util.spec_from_file_location("smartlab_face_node", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SmartLabFaceNodeTests(unittest.TestCase):
    def test_parse_camera_device_accepts_index_or_device_path(self):
        node = load_module()

        self.assertEqual(node.parse_camera_device("0"), 0)
        self.assertEqual(node.parse_camera_device(" 2 "), 2)
        self.assertEqual(node.parse_camera_device("/dev/video52"), "/dev/video52")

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


if __name__ == "__main__":
    unittest.main()

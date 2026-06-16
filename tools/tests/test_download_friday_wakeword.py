import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools import download_friday_wakeword as downloader


class DownloadFridayWakeWordTests(unittest.TestCase):
    def test_resolve_download_plan_requires_classifier_source(self):
        with self.assertRaises(downloader.WakeWordDownloadError):
            downloader.resolve_download_plan(output_dir=Path("wakeword-models/friday"))

    def test_install_from_classifier_file_writes_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            classifier = root / "source.onnx"
            classifier.write_bytes(b"friday-onnx")

            manifest = downloader.install_wakeword_assets(
                output_dir=root / "wakeword",
                classifier_file=classifier,
                downloader=lambda _url: b"feature-model",
            )

            friday = root / "wakeword" / "friday.onnx"
            manifest_path = root / "wakeword" / "manifest.json"
            self.assertEqual(friday.read_bytes(), b"friday-onnx")
            self.assertTrue((root / "wakeword" / "melspectrogram.onnx").exists())
            self.assertTrue((root / "wakeword" / "embedding_model.onnx").exists())
            self.assertEqual(manifest["classifier"]["filename"], "friday.onnx")
            self.assertEqual(
                manifest["classifier"]["sha256"],
                hashlib.sha256(b"friday-onnx").hexdigest(),
            )
            self.assertEqual(json.loads(manifest_path.read_text(encoding="utf-8")), manifest)

    def test_feature_only_download_writes_missing_classifier_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            manifest = downloader.install_wakeword_assets(
                output_dir=root / "wakeword",
                feature_only=True,
                downloader=lambda _url: b"feature-model",
            )

            self.assertTrue((root / "wakeword" / "melspectrogram.onnx").exists())
            self.assertTrue((root / "wakeword" / "embedding_model.onnx").exists())
            self.assertEqual(manifest["classifier"], {"missing": True, "filename": "friday.onnx"})

    def test_install_official_hey_jarvis_url_writes_named_classifier(self):
        urls = []

        def fake_downloader(url):
            urls.append(url)
            if str(url).endswith("hey_jarvis_v0.1.onnx"):
                return b"jarvis-onnx"
            return b"feature-model"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            manifest = downloader.install_wakeword_assets(
                output_dir=root / "jarvis",
                wake_word="hey_jarvis",
                classifier_filename="hey_jarvis_v0.1.onnx",
                classifier_url="https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/hey_jarvis_v0.1.onnx",
                downloader=fake_downloader,
            )

            jarvis = root / "jarvis" / "hey_jarvis_v0.1.onnx"
            self.assertEqual(jarvis.read_bytes(), b"jarvis-onnx")
            self.assertEqual(manifest["wake_word"], "hey_jarvis")
            self.assertEqual(manifest["classifier"]["filename"], "hey_jarvis_v0.1.onnx")
            self.assertIn("hey_jarvis_v0.1.onnx", urls[-1])


if __name__ == "__main__":
    unittest.main()

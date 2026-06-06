#!/usr/bin/env python3
"""Download or assemble local OpenWakeWord ONNX wake-word assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
import urllib.request


FEATURE_MODEL_URLS = {
    "melspectrogram.onnx": "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/melspectrogram.onnx",
    "embedding_model.onnx": "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/embedding_model.onnx",
}


class WakeWordDownloadError(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch_url(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def resolve_download_plan(
    output_dir: Path,
    classifier_url: str | None = None,
    classifier_file: Path | None = None,
    feature_only: bool = False,
    wake_word: str = "friday",
    classifier_filename: str | None = None,
) -> dict:
    wake_word = str(wake_word or "friday").strip() or "friday"
    classifier_filename = str(classifier_filename or f"{wake_word}.onnx").strip()
    if not classifier_filename:
        raise WakeWordDownloadError("Classifier filename is required")
    if Path(classifier_filename).name != classifier_filename:
        raise WakeWordDownloadError("Classifier filename must not include directories")
    if feature_only:
        classifier_url = None
        classifier_file = None
    elif bool(classifier_url) == bool(classifier_file):
        raise WakeWordDownloadError("Provide exactly one classifier source: --classifier-url or --classifier-file")
    return {
        "output_dir": str(output_dir),
        "wake_word": wake_word,
        "feature_models": FEATURE_MODEL_URLS,
        "classifier_url": classifier_url,
        "classifier_file": str(classifier_file) if classifier_file else None,
        "classifier_filename": classifier_filename,
        "feature_only": bool(feature_only),
    }


def write_bytes(path: Path, data: bytes) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {
        "filename": path.name,
        "bytes": len(data),
        "sha256": sha256_bytes(data),
    }


def install_wakeword_assets(
    output_dir: Path,
    classifier_url: str | None = None,
    classifier_file: Path | None = None,
    feature_only: bool = False,
    wake_word: str = "friday",
    classifier_filename: str | None = None,
    downloader=fetch_url,
) -> dict:
    plan = resolve_download_plan(
        output_dir,
        classifier_url=classifier_url,
        classifier_file=classifier_file,
        feature_only=feature_only,
        wake_word=wake_word,
        classifier_filename=classifier_filename,
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        "wake_word": plan["wake_word"],
        "format": "openwakeword-onnx",
        "feature_models": {},
        "classifier": {},
        "sources": {
            "feature_models": FEATURE_MODEL_URLS,
            "classifier_url": classifier_url,
            "classifier_file": str(classifier_file) if classifier_file else None,
        },
    }
    for filename, url in FEATURE_MODEL_URLS.items():
        data = downloader(url)
        manifest["feature_models"][filename] = write_bytes(output_dir / filename, data)

    if plan["feature_only"]:
        manifest["classifier"] = {"missing": True, "filename": plan["classifier_filename"]}
    else:
        classifier_target = output_dir / plan["classifier_filename"]
        if classifier_file:
            classifier_file = Path(classifier_file)
            if not classifier_file.exists():
                raise WakeWordDownloadError(f"Classifier file does not exist: {classifier_file}")
            shutil.copyfile(classifier_file, classifier_target)
            classifier_data = classifier_target.read_bytes()
        else:
            classifier_data = downloader(str(classifier_url))
            classifier_target.write_bytes(classifier_data)
        manifest["classifier"] = {
            "filename": classifier_target.name,
            "bytes": len(classifier_data),
            "sha256": sha256_bytes(classifier_data),
        }

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare OpenWakeWord ONNX assets")
    parser.add_argument("--output-dir", type=Path, default=Path("wakeword-models/friday"))
    parser.add_argument("--wake-word", default="friday")
    parser.add_argument("--classifier-filename", default="")
    parser.add_argument("--classifier-url", default="")
    parser.add_argument("--classifier-file", type=Path)
    parser.add_argument("--features-only", action="store_true")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        manifest = install_wakeword_assets(
            args.output_dir,
            classifier_url=args.classifier_url or None,
            classifier_file=args.classifier_file,
            feature_only=args.features_only,
            wake_word=args.wake_word,
            classifier_filename=args.classifier_filename or None,
        )
    except WakeWordDownloadError as exc:
        print(str(exc))
        return 2
    print(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

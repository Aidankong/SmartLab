import os
import json
import logging
from datetime import datetime
from flask import Flask, request, jsonify
import cv2
import numpy as np
from insightface.app import FaceAnalysis
from config import *

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("FaceRecognition")

face_app = FaceAnalysis(name="buffalo_l", root=MODEL_DIR)
face_app.prepare(ctx_id=0, det_size=(640, 640))

known_faces = {}
unknown_log_dir = os.path.join(DATA_DIR, "unknown_visitors")
os.makedirs(unknown_log_dir, exist_ok=True)


def load_known_faces():
    faces_dir = os.path.join(DATA_DIR, "known_faces")
    os.makedirs(faces_dir, exist_ok=True)
    meta_path = os.path.join(faces_dir, "faces_meta.json")

    if os.path.exists(meta_path):
        with open(meta_path, "r") as f:
            meta = json.load(f)
        for name, info in meta.items():
            embedding = np.load(info["embedding_file"])
            known_faces[name] = {
                "embedding": embedding,
                "greeting": info.get("greeting", f"欢迎 {name}"),
            }
        logger.info(f"Loaded {len(known_faces)} known faces")


def cosine_similarity(a, b):
    return np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))


@app.route("/api/recognize", methods=["POST"])
def recognize():
    file = request.files.get("image")
    if not file:
        return jsonify({"error": "no image"}), 400

    img_array = np.frombuffer(file.read(), np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)

    faces = face_app.get(img)
    if not faces:
        return jsonify({"faces": [], "recognized": []})

    results = []
    for face in faces:
        embedding = face.embedding
        best_match = None
        best_score = -1

        for name, data in known_faces.items():
            score = cosine_similarity(embedding, data["embedding"])
            if score > best_score:
                best_score = score
                best_match = name

        if best_score > SIMILARITY_THRESHOLD and best_match:
            results.append({
                "name": best_match,
                "confidence": float(best_score),
                "greeting": known_faces[best_match]["greeting"],
                "is_known": True,
            })
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            face_img = img[
                max(0, int(face.bbox[1])):int(face.bbox[3]),
                max(0, int(face.bbox[0])):int(face.bbox[2]),
            ]
            save_path = os.path.join(unknown_log_dir, f"{timestamp}.jpg")
            cv2.imwrite(save_path, face_img)
            results.append({
                "name": "unknown",
                "confidence": float(best_score),
                "is_known": False,
                "photo_saved": save_path,
            })

    return jsonify({"faces": len(faces), "recognized": results})


@app.route("/api/register", methods=["POST"])
def register():
    name = request.form.get("name")
    greeting = request.form.get("greeting", f"欢迎 {name}")
    file = request.files.get("image")

    if not name or not file:
        return jsonify({"error": "need name and image"}), 400

    img_array = np.frombuffer(file.read(), np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)

    faces = face_app.get(img)
    if not faces:
        return jsonify({"error": "no face detected"}), 400

    embedding = faces[0].embedding
    faces_dir = os.path.join(DATA_DIR, "known_faces")
    os.makedirs(faces_dir, exist_ok=True)

    emb_path = os.path.join(faces_dir, f"{name}.npy")
    np.save(emb_path, embedding)

    meta_path = os.path.join(faces_dir, "faces_meta.json")
    meta = {}
    if os.path.exists(meta_path):
        with open(meta_path, "r") as f:
            meta = json.load(f)

    meta[name] = {
        "embedding_file": emb_path,
        "greeting": greeting,
        "registered_at": datetime.now().isoformat(),
    }
    with open(meta_path, "w") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    known_faces[name] = {"embedding": embedding, "greeting": greeting}

    return jsonify({"status": "ok", "name": name})


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "known_faces": len(known_faces)})


load_known_faces()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)

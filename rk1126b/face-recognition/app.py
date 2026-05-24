"""
RK1126B 人脸识别服务
使用 RKNN NPU 加速推理，USB/MIPI 摄像头采集
识别结果通过 webhook 推送到 Home Assistant
"""
import os
import json
import time
import logging
import requests
import cv2
import numpy as np
from flask import Flask, request, jsonify
from config import *
from datetime import datetime

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
logger = logging.getLogger("FaceRecognition")

app = Flask(__name__)

# RKNN 人脸检测模型（RK1126B NPU）
# 使用 retinaface 或 scrfd 的 RKNN 量化模型
face_det_model = None
face_rec_model = None

known_faces = {}
unknown_log_dir = os.path.join(DATA_DIR, "unknown_visitors")
known_faces_dir = os.path.join(DATA_DIR, "known_faces")
os.makedirs(unknown_log_dir, exist_ok=True)
os.makedirs(known_faces_dir, exist_ok=True)


def load_rknn_models():
    """加载 RKNN 模型到 NPU"""
    global face_det_model, face_rec_model
    try:
        from rknnlite.api import RKNNLite
        # 人脸检测模型
        det_model_path = os.path.join(MODEL_DIR, "face_detection.rknn")
        if os.path.exists(det_model_path):
            face_det_model = RKNNLite()
            face_det_model.load_rknn(det_model_path)
            face_det_model.init_runtime(target=None)  # 自动选择 NPU 核心
            logger.info("Loaded face detection RKNN model on NPU")
        else:
            logger.warning(f"Detection model not found: {det_model_path}, falling back to OpenCV DNN")

        # 人脸特征提取模型
        rec_model_path = os.path.join(MODEL_DIR, "face_recognition.rknn")
        if os.path.exists(rec_model_path):
            face_rec_model = RKNNLite()
            face_rec_model.load_rknn(rec_model_path)
            face_rec_model.init_runtime(target=None)
            logger.info("Loaded face recognition RKNN model on NPU")
        else:
            logger.warning(f"Recognition model not found: {rec_model_path}")

    except ImportError:
        logger.warning("rknnlite not available, using OpenCV DNN fallback")
        face_det_model = None
        face_rec_model = None


# OpenCV DNN 回退方案
opencv_det_net = None
opencv_rec_net = None


def parse_det_output(outputs, image_width, image_height):
    """解析 RKNN 检测输出。

    不同 RKNN 人脸检测模型的输出张量格式差异很大，不能在没有模型说明时硬猜。
    这里显式抛出异常，让调用方自动回退到 OpenCV/Haar，避免生产服务崩溃。
    """
    raise NotImplementedError(
        "RKNN detection output parser is model-specific; "
        "set it after choosing the exact face_detection.rknn model"
    )


def load_opencv_fallback():
    """OpenCV DNN 回退（无 NPU 时使用）"""
    global opencv_det_net, opencv_rec_net
    try:
        det_path = os.path.join(MODEL_DIR, "face_detection.caffemodel")
        det_proto = os.path.join(MODEL_DIR, "face_detection.prototxt")
        if os.path.exists(det_path) and os.path.exists(det_proto):
            opencv_det_net = cv2.dnn.readNetFromCaffe(det_proto, det_path)
            logger.info("Loaded OpenCV DNN face detection fallback")

        rec_path = os.path.join(MODEL_DIR, "face_recognition.onnx")
        if os.path.exists(rec_path):
            opencv_rec_net = cv2.dnn.readNetFromONNX(rec_path)
            logger.info("Loaded OpenCV DNN face recognition fallback")
    except Exception as e:
        logger.error(f"Failed to load OpenCV fallback: {e}")


def detect_faces(img):
    """人脸检测"""
    global face_det_model
    h, w = img.shape[:2]
    if face_det_model:
        try:
            # RKNN NPU 推理
            input_img = cv2.resize(img, (320, 320))
            input_img = input_img.astype(np.float32)
            input_img -= [104, 117, 123]
            outputs = face_det_model.inference(inputs=[input_img])
            return parse_det_output(outputs, w, h)
        except NotImplementedError as e:
            logger.warning(f"{e}; falling back to OpenCV/Haar detection")
            face_det_model = None
        except Exception as e:
            logger.error(f"RKNN face detection failed: {e}; falling back to OpenCV/Haar detection")
            face_det_model = None

    if opencv_det_net:
        # OpenCV DNN 回退
        blob = cv2.dnn.blobFromImage(cv2.resize(img, (300, 300)), 1.0, (300, 300), [104, 117, 123])
        opencv_det_net.setInput(blob)
        detections = opencv_det_net.forward()
        boxes = []
        for i in range(detections.shape[2]):
            confidence = detections[0, 0, i, 2]
            if confidence > 0.7:
                x1 = int(detections[0, 0, i, 3] * w)
                y1 = int(detections[0, 0, i, 4] * h)
                x2 = int(detections[0, 0, i, 5] * w)
                y2 = int(detections[0, 0, i, 6] * h)
                boxes.append((x1, y1, x2, y2, confidence))
        return boxes
    else:
        # Haar 回退（最低保障）
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        rects = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(80, 80))
        return [(x, y, x + w, y + h, 0.9) for (x, y, w, h) in rects]


def extract_embedding(face_img):
    """提取人脸特征向量"""
    face_aligned = cv2.resize(face_img, (112, 112))
    face_aligned = face_aligned.astype(np.float32) / 255.0

    if face_rec_model:
        embedding = face_rec_model.inference(inputs=[face_aligned.reshape(1, 112, 112, 3)])[0]
        return embedding.flatten()
    elif opencv_rec_net:
        blob = cv2.dnn.blobFromImage(face_aligned, 1.0 / 255, (112, 112))
        opencv_rec_net.setInput(blob)
        return opencv_rec_net.forward().flatten()
    else:
        # 简单像素特征回退（仅用于测试，精度很低）
        return face_aligned.flatten()


def load_known_faces():
    meta_path = os.path.join(known_faces_dir, "faces_meta.json")
    if os.path.exists(meta_path):
        with open(meta_path, "r") as f:
            meta = json.load(f)
        for name, info in meta.items():
            emb_path = info["embedding_file"]
            if os.path.exists(emb_path):
                embedding = np.load(emb_path)
                known_faces[name] = {
                    "embedding": embedding,
                    "greeting": info.get("greeting", f"欢迎 {name}"),
                }
        logger.info(f"Loaded {len(known_faces)} known faces")


def cosine_similarity(a, b):
    return np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-8)


def save_unknown_face(img, box):
    x1, y1, x2, y2 = [max(0, int(v)) for v in box[:4]]
    face_img = img[y1:y2, x1:x2]
    if face_img.size == 0:
        return None
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    save_path = os.path.join(unknown_log_dir, f"{timestamp}.jpg")
    cv2.imwrite(save_path, face_img)
    return save_path


# --- API 端点 ---

@app.route("/api/recognize", methods=["POST"])
def recognize():
    file = request.files.get("image")
    if not file:
        return jsonify({"error": "no image"}), 400

    img_array = np.frombuffer(file.read(), np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
    if img is None:
        return jsonify({"error": "invalid image"}), 400

    boxes = detect_faces(img)
    if not boxes:
        return jsonify({"faces": 0, "recognized": []})

    results = []
    for box in boxes:
        x1, y1, x2, y2 = [max(0, int(v)) for v in box[:4]]
        face_img = img[y1:y2, x1:x2]
        if face_img.size == 0:
            continue

        embedding = extract_embedding(face_img)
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
            photo_path = save_unknown_face(img, box)
            results.append({
                "name": "unknown",
                "confidence": float(best_score),
                "is_known": False,
                "photo_saved": photo_path,
            })

    return jsonify({"faces": len(boxes), "recognized": results})


@app.route("/api/register", methods=["POST"])
def register():
    name = request.form.get("name")
    greeting = request.form.get("greeting", f"欢迎 {name}")
    file = request.files.get("image")

    if not name or not file:
        return jsonify({"error": "need name and image"}), 400

    img_array = np.frombuffer(file.read(), np.uint8)
    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)

    boxes = detect_faces(img)
    if not boxes:
        return jsonify({"error": "no face detected"}), 400

    x1, y1, x2, y2 = [max(0, int(v)) for v in boxes[0][:4]]
    face_img = img[y1:y2, x1:x2]
    embedding = extract_embedding(face_img)

    emb_path = os.path.join(known_faces_dir, f"{name}.npy")
    np.save(emb_path, embedding)

    meta_path = os.path.join(known_faces_dir, "faces_meta.json")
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
    logger.info(f"Registered face: {name}")

    return jsonify({"status": "ok", "name": name})


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "known_faces": len(known_faces),
        "npu_active": face_det_model is not None,
    })


# --- 摄像头轮询（后台线程） ---

def camera_poll_loop():
    """后台摄像头轮询，识别到人脸后推送到 HA"""
    import threading
    time.sleep(5)  # 等待服务启动完成

    cap = cv2.VideoCapture(CAMERA_DEVICE)
    if not cap.isOpened():
        logger.error(f"Cannot open camera device {CAMERA_DEVICE}")
        return

    last_cooldown = {}
    logger.info(f"Camera polling started on device {CAMERA_DEVICE}")

    while True:
        ret, frame = cap.read()
        if not ret:
            logger.warning("Failed to read frame, reconnecting...")
            cap.release()
            time.sleep(3)
            cap = cv2.VideoCapture(CAMERA_DEVICE)
            continue

        boxes = detect_faces(frame)
        if not boxes:
            time.sleep(POLL_INTERVAL)
            continue

        _, img_encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])

        try:
            resp = requests.post(
                "http://127.0.0.1:5000/api/recognize",
                files={"image": ("frame.jpg", img_encoded.tobytes())},
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                for person in data.get("recognized", []):
                    name = person["name"]
                    now = time.time()
                    if name in last_cooldown and now - last_cooldown[name] < 30:
                        continue
                    last_cooldown[name] = now

                    if HA_TOKEN:
                        headers = {"Authorization": f"Bearer {HA_TOKEN}", "Content-Type": "application/json"}
                    else:
                        headers = {"Content-Type": "application/json"}
                    payload = {
                        "name": name,
                        "is_known": person["is_known"],
                        "confidence": person["confidence"],
                        "greeting": person.get("greeting", ""),
                    }
                    requests.post(HA_WEBHOOK, json=payload, headers=headers, timeout=5)
                    logger.info(f"Detected: {name} ({person['confidence']:.2f})")

        except requests.RequestException as e:
            logger.error(f"Webhook push failed: {e}")

        time.sleep(POLL_INTERVAL)


# 启动
load_known_faces()
load_rknn_models()
if not face_det_model:
    load_opencv_fallback()

# 在后台线程启动摄像头轮询
import threading
poll_thread = threading.Thread(target=camera_poll_loop, daemon=True)
poll_thread.start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)

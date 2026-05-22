import os
import time
import logging
import requests
import cv2

logger = logging.getLogger("CameraPoll")

CAMERA_URL = os.environ.get("CAMERA_URL", "rtsp://192.168.1.200:554/stream1")
POLL_INTERVAL = int(os.environ.get("POLL_INTERVAL", "3"))
FACE_API = os.environ.get("FACE_API", "http://localhost:5000")
HA_WEBHOOK = os.environ.get("HA_WEBHOOK", "http://localhost:8123/api/webhook/face_detected")
HA_TOKEN = os.environ.get("HA_TOKEN", "")


def poll_camera():
    cap = cv2.VideoCapture(CAMERA_URL)
    if not cap.isOpened():
        logger.error(f"Cannot open camera: {CAMERA_URL}")
        return

    last_cooldown = {}

    while True:
        ret, frame = cap.read()
        if not ret:
            logger.warning("Failed to read frame, reconnecting...")
            cap.release()
            time.sleep(5)
            cap = cv2.VideoCapture(CAMERA_URL)
            continue

        _, img_encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])

        try:
            resp = requests.post(
                f"{FACE_API}/api/recognize",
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

                    headers = {
                        "Authorization": f"Bearer {HA_TOKEN}",
                        "Content-Type": "application/json",
                    }
                    payload = {
                        "name": name,
                        "is_known": person["is_known"],
                        "confidence": person["confidence"],
                        "greeting": person.get("greeting", ""),
                    }
                    requests.post(HA_WEBHOOK, json=payload, headers=headers, timeout=5)
                    logger.info(f"Detected: {name} ({person['confidence']:.2f})")

        except requests.RequestException as e:
            logger.error(f"API request failed: {e}")

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    poll_camera()

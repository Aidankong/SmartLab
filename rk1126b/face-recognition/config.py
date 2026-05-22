import os

DATA_DIR = os.environ.get("DATA_DIR", "/opt/smartlab-face/data")
MODEL_DIR = os.environ.get("MODEL_DIR", "/opt/smartlab-face/models")
SIMILARITY_THRESHOLD = float(os.environ.get("SIMILARITY_THRESHOLD", "0.45"))
CAMERA_DEVICE = int(os.environ.get("CAMERA_DEVICE", "0"))
HA_WEBHOOK = os.environ.get("HA_WEBHOOK", "http://192.168.1.100:8123/api/webhook/face_detected")
HA_TOKEN = os.environ.get("HA_TOKEN", "")
POLL_INTERVAL = float(os.environ.get("POLL_INTERVAL", "1.0"))

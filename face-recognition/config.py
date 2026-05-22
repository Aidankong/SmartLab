import os

DATA_DIR = os.environ.get("DATA_DIR", "/data")
MODEL_DIR = os.environ.get("MODEL_DIR", "/models")
SIMILARITY_THRESHOLD = float(os.environ.get("SIMILARITY_THRESHOLD", "0.45"))

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL_CONFIG = ROOT / "models" / "best.json"
KB_DIR = ROOT / "apps" / "kb" / "guidelines"
STATIC_DIR = ROOT / "apps" / "static" / "public"

STREAM_ON_START = os.environ.get("STREAM_ON_START", "true") == "true"
STREAM_INTERVAL_SECONDS = float(os.environ.get("STREAM_INTERVAL_SECONDS", "2"))
MAX_TRANSACTIONS = 500

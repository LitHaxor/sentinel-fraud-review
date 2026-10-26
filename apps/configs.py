import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL_CONFIG = ROOT / "models" / "best.json"
KB_DIR = ROOT / "apps" / "kb" / "guidelines"
STATIC_DIR = ROOT / "apps" / "static" / "public"

STREAM_ON_START = os.environ.get("STREAM_ON_START", "true") == "true"
STREAM_INTERVAL_SECONDS = float(os.environ.get("STREAM_INTERVAL_SECONDS", "2"))
MAX_TRANSACTIONS = 500

# Where state, the stream and the model come from. The defaults keep everything local and
# in memory; the Kubernetes deployment switches them to DynamoDB, Kinesis and S3, and the
# bundle image sets MODEL_SOURCE=dir (model files baked into MODEL_CACHE_DIR).
STORE = os.environ.get("STORE", "memory")
STREAM_SOURCE = os.environ.get("STREAM_SOURCE", "local")
MODEL_SOURCE = os.environ.get("MODEL_SOURCE", "local")

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
TABLE_TRANSACTIONS = os.environ.get("TABLE_TRANSACTIONS", "fraud-transactions")
TABLE_HISTORY = os.environ.get("TABLE_HISTORY", "fraud-history")
TABLE_META = os.environ.get("TABLE_META", "fraud-meta")
MODEL_BUCKET = os.environ.get("MODEL_BUCKET", "fraud-models-local")
STREAM_NAME = os.environ.get("STREAM_NAME", "fraud-transactions")
MODEL_CACHE_DIR = Path(os.environ.get("MODEL_CACHE_DIR", "/models"))

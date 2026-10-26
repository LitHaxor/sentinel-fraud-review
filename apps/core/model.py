import json
import threading

import boto3
from botocore.exceptions import ClientError

from apps import configs
from utils import llm

# One model on one GPU: calls take turns.
_lock = threading.Lock()
_loaded = {}


def uses_model_folder():
    # s3: downloaded into the folder at startup. dir: already in the folder (the bundle image).
    return configs.MODEL_SOURCE in ["s3", "dir"]


def settings():
    if uses_model_folder():
        return json.loads((configs.MODEL_CACHE_DIR / "best.json").read_text())
    return json.loads(configs.MODEL_CONFIG.read_text())


# The files the app cannot run without. A pod that starts while the upload is still going
# must stop here instead of passing its health check with half a model.
REQUIRED_FILES = [
    "best.json",
    "adapter/adapter_config.json",
    "adapter/adapter_model.safetensors",
    "base/config.json",
    "base/model.safetensors",
]


def fetch_model_files():
    """Download best.json, adapter/ and base/ from the model bucket, once."""
    s3 = boto3.client("s3", region_name=configs.AWS_REGION)
    bucket = configs.MODEL_BUCKET
    folder = configs.MODEL_CACHE_DIR
    try:
        s3.head_bucket(Bucket=bucket)
    except ClientError:
        raise RuntimeError(f"missing S3 bucket: {bucket}") from None

    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket):
        for item in page.get("Contents", []):
            target = folder / item["Key"]
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            s3.download_file(bucket, item["Key"], str(target))

    for key in REQUIRED_FILES:
        if not (folder / key).exists():
            raise RuntimeError(f"missing model file in s3://{bucket}: {key}")
    return folder


def check_model_files():
    """The bundle image: every required file must already be in the folder."""
    folder = configs.MODEL_CACHE_DIR
    for key in REQUIRED_FILES:
        if not (folder / key).exists():
            raise RuntimeError(f"missing model file in {folder}: {key}")


def _load():
    if "model" not in _loaded:
        config = settings()
        if uses_model_folder():
            base_model = str(configs.MODEL_CACHE_DIR / "base")
            adapter = configs.MODEL_CACHE_DIR / "adapter"
        else:
            base_model = config["base_model"]
            adapter = configs.ROOT / config["adapter"]
        tokenizer, model = llm.load(base_model, adapter)
        _loaded["tokenizer"] = tokenizer
        _loaded["model"] = model
    return _loaded["tokenizer"], _loaded["model"]


def score(text):
    with _lock:
        tokenizer, model = _load()
        return llm.fraud_probability(tokenizer, model, [text])[0]


def chat(messages):
    with _lock:
        tokenizer, model = _load()
        return llm.chat(tokenizer, model, messages)

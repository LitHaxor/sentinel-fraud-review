import json
import threading

from apps import configs
from utils import llm

# One model on one GPU: calls take turns.
_lock = threading.Lock()
_loaded = {}


def settings():
    return json.loads(configs.MODEL_CONFIG.read_text())


def _load():
    if "model" not in _loaded:
        config = settings()
        tokenizer, model = llm.load(config["base_model"], configs.ROOT / config["adapter"])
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

import pytest
from fastapi.testclient import TestClient

from apps import configs
from apps.core import model, state
from apps.main import app

SETTINGS = {
    "name": "test-model",
    "base_model": "none",
    "adapter": "none",
    "threshold": 0.15,
    "hold_threshold": 0.5,
    "category_fraud_rates": {
        "entertainment": 0.0022,
        "food_dining": 0.0016,
        "gas_transport": 0.0041,
        "grocery_net": 0.0027,
        "grocery_pos": 0.0126,
        "health_fitness": 0.0015,
        "home": 0.0015,
        "kids_pets": 0.0019,
        "misc_net": 0.013,
        "misc_pos": 0.0028,
        "personal_care": 0.0022,
        "shopping_net": 0.0159,
        "shopping_pos": 0.0063,
        "travel": 0.0027,
    },
}

FAKE_EXPLANATION = "Held because the amount is far above the card's normal."


def fake_score(text):
    # The fake model calls anything of $500 or more fraud.
    first_line = text.splitlines()[0]
    amount = float(first_line.split("$")[1].split(" ")[0])
    if amount >= 500:
        return 0.95
    return 0.05


def fake_chat(messages):
    return FAKE_EXPLANATION


@pytest.fixture
def fake_model(monkeypatch):
    monkeypatch.setattr(model, "settings", lambda: SETTINGS)
    monkeypatch.setattr(model, "score", fake_score)
    monkeypatch.setattr(model, "chat", fake_chat)


@pytest.fixture
def client(monkeypatch, fake_model):
    monkeypatch.setattr(configs, "STREAM_ON_START", False)
    state.reset()
    with TestClient(app) as test_client:
        yield test_client
    state.reset()

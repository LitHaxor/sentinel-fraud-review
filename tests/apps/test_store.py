import logging

import pytest

from apps import configs
from apps.core import state, store
from tests.apps.aws_fixtures import create_tables, create_transactions_table, fake_aws  # noqa: F401


def record(txn_id, time, card_id="card_a", probability=0.9532):
    return {
        "txn_id": txn_id,
        "time": time,
        "card_id": card_id,
        "amount": 829.19,
        "probability": probability,
        "status": "held",
        "review": None,
        "chat": [{"role": "admin", "content": "why?"}],
    }


def history_txn(txn_id, time, card_id):
    return {"txn_id": txn_id, "time": time, "card_id": card_id, "amount": 12.5}


@pytest.fixture
def dynamodb_store(fake_aws, monkeypatch):  # noqa: F811
    monkeypatch.setattr(configs, "STORE", "dynamodb")
    create_tables()
    state.reset()
    yield
    state.reset()


def test_record_round_trips(dynamodb_store):
    original = record("t1", "2026-12-24T10:00:00")
    store.save_record(original)
    state.transactions.clear()

    store.load()

    assert state.transactions["t1"] == original
    assert state.transactions["t1"]["probability"] == 0.9532


def test_load_keeps_newest_and_order(dynamodb_store, monkeypatch):
    monkeypatch.setattr(configs, "MAX_TRANSACTIONS", 2)
    store.save_record(record("t1", "2026-12-24T10:00:00"))
    store.save_record(record("t2", "2026-12-24T10:05:00"))
    store.save_record(record("t3", "2026-12-24T10:10:00"))

    store.load()

    assert list(state.transactions) == ["t2", "t3"]


def test_saving_again_replaces_the_record(dynamodb_store):
    first = record("t1", "2026-12-24T10:00:00")
    store.save_record(first)
    first["status"] = "released"
    store.save_record(first)
    state.transactions.clear()

    store.load()

    assert len(state.transactions) == 1
    assert state.transactions["t1"]["status"] == "released"


def test_history_round_trips_per_card(dynamodb_store):
    store.save_history(history_txn("h2", "2026-12-24T09:00:00", "card_a"))
    store.save_history(history_txn("h1", "2026-12-24T08:00:00", "card_a"))
    store.save_history(history_txn("h3", "2026-12-24T08:30:00", "card_b"))

    store.load()

    ids_a = [txn["txn_id"] for txn in state.card_history["card_a"]]
    assert ids_a == ["h1", "h2"]
    assert len(state.card_history["card_b"]) == 1


def test_memory_mode_makes_no_aws_calls(monkeypatch):
    monkeypatch.setattr(configs, "STORE", "memory")
    state.reset()
    store.save_record(record("t1", "2026-12-24T10:00:00"))
    store.save_history(history_txn("h1", "2026-12-24T08:00:00", "card_a"))
    store.load()
    store.check_tables()
    assert state.transactions == {}


def test_write_failure_is_logged_not_raised(fake_aws, monkeypatch, caplog):  # noqa: F811
    monkeypatch.setattr(configs, "STORE", "dynamodb")
    with caplog.at_level(logging.ERROR):
        result = store.save_record(record("t1", "2026-12-24T10:00:00"))
    assert result is None
    assert "could not save transaction t1" in caplog.text


def test_check_tables_names_the_missing_table(fake_aws, monkeypatch):  # noqa: F811
    monkeypatch.setattr(configs, "STORE", "dynamodb")
    create_transactions_table()
    with pytest.raises(RuntimeError, match="missing DynamoDB table: fraud-history"):
        store.check_tables()


def test_app_persists_scoring_decisions_and_chat(dynamodb_store, client):
    held = {
        "txn_id": "t1",
        "time": "2020-06-21T23:14:00",
        "card_id": "card_0001",
        "merchant": "Kub-Mann",
        "category": "shopping_net",
        "amount": 829.19,
        "age": 45,
        "city_pop": 3495,
    }
    client.post("/api/v1/transactions", json=held)
    client.post("/api/v1/transactions/t1/decision", json={"action": "request_verification"})
    client.post("/api/v1/transactions/t1/chat", json={"message": "What did they say?"})

    # A restart: memory is gone, DynamoDB is not.
    state.reset()
    store.load()

    saved = state.transactions["t1"]
    assert saved["status"] == "verification_requested"
    assert saved["review"] is not None
    assert saved["chat"][-1]["role"] == "assistant"
    assert [txn["txn_id"] for txn in state.card_history["card_0001"]] == ["t1"]


def test_generated_past_history_is_persisted(dynamodb_store):
    from apps.endpoints.v1.stream import service as stream_service

    stream_service.load_history()
    cards = list(state.card_history)
    state.reset()

    store.load()

    assert sorted(state.card_history) == sorted(cards)


def test_health_reports_modes(client):
    body = client.get("/api/v1/health").json()
    assert body["store"] == "memory"
    assert body["stream_source"] == "local"
    assert body["model_source"] == "local"

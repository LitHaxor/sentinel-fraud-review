import asyncio
import math
from datetime import datetime, timezone

import pandas as pd

from apps import configs
from apps.core import model, state, store
from apps.endpoints.v1.agent import cards, graph
from utils.features import FEATURE_COLUMNS, add_features
from utils.text import transaction_text

HISTORY_PER_CARD = 300
DECISIONS = {
    "release": "released",
    "block": "blocked",
    "request_verification": "verification_requested",
}
OPEN_STATUSES = ["held", "verification_requested"]
EVENTS = {
    "release": "You released this transaction.",
    "block": "You blocked the card.",
    "request_verification": "You asked the customer to confirm this transaction.",
}


def card_features(txn):
    history = state.card_history.get(txn["card_id"], [])
    rows = pd.DataFrame(history + [txn])
    rows["time"] = pd.to_datetime(rows["time"])
    features = add_features(rows, model.settings()["category_fraud_rates"])
    return features[features["txn_id"] == txn["txn_id"]].iloc[0]


def remember(txn):
    history = state.card_history.setdefault(txn["card_id"], [])
    history.append(txn)
    state.card_history[txn["card_id"]] = history[-HISTORY_PER_CARD:]
    store.save_history(txn)


def number(value):
    # JSON has no NaN, so a missing value goes out as null.
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return float(value)


def build_record(txn, row, text, probability):
    threshold = model.settings()["hold_threshold"]
    features = {}
    for column in FEATURE_COLUMNS:
        features[column] = number(row[column])

    return {
        "txn_id": txn["txn_id"],
        "time": txn["time"],
        "card_id": txn["card_id"],
        "merchant": txn["merchant"],
        "category": txn["category"],
        "amount": txn["amount"],
        "features": features,
        "text": text,
        "probability": round(probability, 4),
        "threshold": threshold,
        "status": "held" if probability >= threshold else "approved",
        "injected_fraud": txn.get("injected_fraud"),
        "review": None,
        "decision": None,
        "chat": [],
    }


def keep_recent():
    while len(state.transactions) > configs.MAX_TRANSACTIONS:
        oldest = next(iter(state.transactions))
        del state.transactions[oldest]


async def process(txn):
    row = card_features(txn)
    text = transaction_text(row)
    probability = await asyncio.to_thread(model.score, text)
    remember(txn)

    record = build_record(txn, row, text, probability)
    state.transactions[record["txn_id"]] = record
    keep_recent()
    store.save_record(record)
    await state.broadcast("transaction", record)

    if record["status"] == "held":
        await review(record)
    return record


async def review(record):
    result = await asyncio.to_thread(graph.review, record)
    card = result.pop("card")
    record["review"] = result
    await state.broadcast("review", {"txn_id": record["txn_id"], "review": record["review"]})

    # The review ends in the chat with a card asking the admin to approve the recommendation.
    add_card(record, result["recommendation"], card)
    store.save_record(record)
    await broadcast_chat(record)


def add_card(record, text, card):
    record["chat"].append({"role": "assistant", "content": text, "card": card, "answer": None})


def add_event(record, text):
    record["chat"].append({"role": "event", "content": text})


async def broadcast_chat(record):
    await state.broadcast("chat", {"txn_id": record["txn_id"], "chat": record["chat"]})


def newest(limit):
    records = list(state.transactions.values())
    records.reverse()
    return records[:limit]


def now():
    return datetime.now(timezone.utc).isoformat()


def close_open_cards(record):
    # A decision answers every card still waiting, so no old card can be pressed later.
    for message in record["chat"]:
        if "card" in message and message["answer"] is None:
            message["answer"] = {"action": "superseded", "time": now()}


async def decide(record, action, note):
    record["status"] = DECISIONS[action]
    record["decision"] = {"action": action, "note": note, "time": now()}
    close_open_cards(record)

    event = EVENTS[action]
    if note:
        event = f"{event} Note: {note}"
    add_event(record, event)
    if action == "request_verification":
        add_card(record, "I will wait for the customer's answer.", cards.verification_card())
    store.save_record(record)

    await state.broadcast("status", record)
    await broadcast_chat(record)
    return record


async def answer(record, index, action, note):
    record["chat"][index]["answer"] = {"action": action, "time": now()}
    if action != "dismiss":
        return await decide(record, action, note)
    add_event(record, "You dismissed the suggestion.")
    store.save_record(record)
    await broadcast_chat(record)
    return record


async def chat(record, message):
    record["chat"].append({"role": "admin", "content": message})
    result = await asyncio.to_thread(graph.chat, record, message)
    if result["card"] is None:
        record["chat"].append({"role": "assistant", "content": result["reply"]})
    else:
        add_card(record, result["reply"], result["card"])
    store.save_record(record)
    await broadcast_chat(record)
    return result

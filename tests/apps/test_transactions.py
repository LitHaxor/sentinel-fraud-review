from tests.apps.conftest import FAKE_EXPLANATION

URL = "/api/v1/transactions"


def txn(**changes):
    values = {
        "txn_id": "t1",
        "time": "2020-06-21T23:14:00",
        "card_id": "card_0001",
        "merchant": "Kub-Mann",
        "category": "shopping_net",
        "amount": 829.19,
        "age": 45,
        "city_pop": 3495,
    }
    values.update(changes)
    return values


def test_health(client):
    body = client.get("/api/v1/health").json()
    assert body == {
        "status": "ok",
        "model": "test-model",
        "threshold": 0.5,
        "store": "memory",
        "stream_source": "local",
        "model_source": "local",
    }


def test_small_transaction_is_approved_without_review(client):
    record = client.post(URL, json=txn(amount=12.5)).json()
    assert record["status"] == "approved"
    assert record["review"] is None
    assert record["text"].startswith("Amount: $12.50 at Kub-Mann")


def test_large_night_transaction_is_held_and_reviewed(client):
    record = client.post(URL, json=txn()).json()
    assert record["status"] == "held"
    assert record["probability"] == 0.95
    assert record["review"]["explanation"] == FAKE_EXPLANATION
    assert "It happened at night, at 23:00 hours." in record["review"]["facts"]
    assert len(record["review"]["guidelines"]) > 0


def test_card_history_feeds_the_next_transaction(client):
    client.post(URL, json=txn(txn_id="a", amount=50.0, time="2020-06-21T10:00:00"))
    record = client.post(URL, json=txn(txn_id="b", amount=100.0, time="2020-06-21T10:30:00")).json()
    assert record["features"]["txn_count_1h"] == 1
    assert record["features"]["amount_ratio_30d"] == 2.0


def test_list_is_newest_first(client):
    client.post(URL, json=txn(txn_id="a", amount=10.0))
    client.post(URL, json=txn(txn_id="b", amount=20.0))
    ids = [record["txn_id"] for record in client.get(URL).json()]
    assert ids == ["b", "a"]


def test_duplicate_and_unknown_transactions(client):
    client.post(URL, json=txn(amount=10.0))
    assert client.post(URL, json=txn(amount=10.0)).status_code == 409
    assert client.get(f"{URL}/missing").status_code == 404


def test_admin_releases_a_held_transaction(client):
    client.post(URL, json=txn())
    response = client.post(f"{URL}/t1/decision", json={"action": "release", "note": "confirmed"})
    assert response.json()["status"] == "released"
    assert response.json()["decision"]["note"] == "confirmed"

    again = client.post(f"{URL}/t1/decision", json={"action": "block"})
    assert again.status_code == 409


def test_request_verification_keeps_the_transaction_open(client):
    client.post(URL, json=txn())
    first = client.post(f"{URL}/t1/decision", json={"action": "request_verification"})
    assert first.json()["status"] == "verification_requested"
    second = client.post(f"{URL}/t1/decision", json={"action": "block"})
    assert second.json()["status"] == "blocked"


def test_approved_transaction_cannot_be_decided(client):
    client.post(URL, json=txn(amount=10.0))
    assert client.post(f"{URL}/t1/decision", json={"action": "block"}).status_code == 409


def test_approved_transaction_can_be_chatted_about(client):
    client.post(URL, json=txn(amount=10.0))
    response = client.post(f"{URL}/t1/chat", json={"message": "Why was this approved?"})
    assert response.status_code == 200

    record = client.get(f"{URL}/t1").json()
    assert record["status"] == "approved"
    assert [message["role"] for message in record["chat"]] == ["admin", "assistant"]


def test_chat_replies_with_guidelines_and_keeps_history(client):
    client.post(URL, json=txn())
    body = client.post(f"{URL}/t1/chat", json={"message": "How do I verify with an OTP?"}).json()
    assert body["reply"] == FAKE_EXPLANATION
    assert body["guidelines"][0]["doc"].endswith(".md")

    record = client.get(f"{URL}/t1").json()
    # The review's decision card comes first, then the admin's question and the reply.
    assert [message["role"] for message in record["chat"]] == ["assistant", "admin", "assistant"]


def answer(client, index, action, note=""):
    return client.post(f"{URL}/t1/chat/{index}/answer", json={"action": action, "note": note})


def test_held_transaction_gets_a_decision_card_in_the_chat(client):
    record = client.post(URL, json=txn()).json()
    card_message = record["chat"][0]
    assert card_message["role"] == "assistant"
    assert card_message["answer"] is None
    assert card_message["card"]["options"][0] == {
        "action": "block",
        "label": "Block card",
        "recommended": True,
    }


def test_answering_the_card_decides_and_logs_an_event(client):
    client.post(URL, json=txn())
    record = answer(client, 0, "release", "customer confirmed by phone").json()

    assert record["status"] == "released"
    assert record["chat"][0]["answer"]["action"] == "release"
    assert record["chat"][-1] == {
        "role": "event",
        "content": "You released this transaction. Note: customer confirmed by phone",
    }


def test_request_verification_adds_a_follow_up_card(client):
    client.post(URL, json=txn())
    record = answer(client, 0, "request_verification").json()

    assert record["status"] == "verification_requested"
    follow_up = record["chat"][-1]
    assert [option["action"] for option in follow_up["card"]["options"]] == ["release", "block"]

    final = answer(client, len(record["chat"]) - 1, "block").json()
    assert final["status"] == "blocked"


def test_card_cannot_be_answered_twice_or_with_an_option_it_does_not_offer(client):
    client.post(URL, json=txn())
    assert answer(client, 0, "dismiss").status_code == 422
    assert answer(client, 0, "release").status_code == 200
    assert answer(client, 0, "block").status_code == 409

    events = client.get(f"{URL}/t1").json()["chat"]
    event_index = len(events) - 1
    assert answer(client, event_index, "block").status_code == 404
    assert answer(client, 99, "block").status_code == 404


def test_asking_for_an_action_in_chat_offers_a_card_that_can_be_dismissed(client):
    client.post(URL, json=txn())
    body = client.post(f"{URL}/t1/chat", json={"message": "Should I block the card?"}).json()
    assert [option["action"] for option in body["card"]["options"]] == ["block", "dismiss"]

    chat = client.get(f"{URL}/t1").json()["chat"]
    record = answer(client, len(chat) - 1, "dismiss").json()
    assert record["status"] == "held"
    assert record["chat"][-1] == {"role": "event", "content": "You dismissed the suggestion."}


def test_decision_endpoint_closes_open_cards(client):
    client.post(URL, json=txn())
    record = client.post(f"{URL}/t1/decision", json={"action": "release"}).json()
    assert record["chat"][0]["answer"]["action"] == "superseded"
    assert record["chat"][-1] == {"role": "event", "content": "You released this transaction."}


def test_websocket_receives_new_transactions(client):
    with client.websocket_connect("/api/v1/ws") as websocket:
        client.post(URL, json=txn(amount=12.5))
        message = websocket.receive_json()
    assert message["type"] == "transaction"
    assert message["data"]["txn_id"] == "t1"


def test_stream_starts_and_stops(client):
    assert client.post("/api/v1/stream/start").json()["running"] is True
    assert client.post("/api/v1/stream/stop").json()["running"] is False

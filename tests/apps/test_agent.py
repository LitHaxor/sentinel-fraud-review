from apps import configs
from apps.core import model
from apps.endpoints.v1.agent import graph, prompts
from apps.endpoints.v1.agent.kb import load_sections, search


def record(probability=0.95, **feature_changes):
    features = {
        "amount": 829.19,
        "log_amount": 2.92,
        "hour": 23.0,
        "is_night": 1.0,
        "day_of_week": 6.0,
        "age": 45.0,
        "log_city_pop": 3.54,
        "category_fraud_rate": 0.0159,
        "amount_mean_30d": 52.1,
        "amount_ratio_30d": 15.9,
        "txn_count_1h": 3.0,
        "txn_count_24h": 7.0,
        "seconds_since_last": 2700.0,
    }
    features.update(feature_changes)
    return {
        "txn_id": "t1",
        "card_id": "card_0001",
        "amount": features["amount"],
        "category": "shopping_net",
        "text": "Amount: $829.19 at Kub-Mann, category shopping_net.",
        "probability": probability,
        "threshold": 0.5,
        "status": "held",
        "features": features,
        "review": None,
    }


def test_guidelines_are_split_into_sections():
    sections = load_sections(configs.KB_DIR)
    docs = {section["doc"] for section in sections}
    assert "kyc_verification.md" in docs
    assert len(docs) == 6
    for section in sections:
        assert section["title"]
        assert section["text"]


def test_search_finds_the_kyc_guideline():
    results = search("how do I verify the customer's identity with an OTP", k=3)
    assert results[0]["doc"] == "kyc_verification.md"


def test_search_finds_the_night_time_pattern():
    results = search("transaction at night, 23:00", k=3)
    titles = [result["title"] for result in results]
    assert "Night-time spend (22:00 to 03:59)" in titles


def test_strong_case_recommends_block(fake_model):
    result = graph.review(record())
    assert result["recommendation"] == graph.BLOCK
    assert result["facts"] == [
        "The fraud model gave 0.95; transactions at or above 0.50 are held.",
        "The amount $829.19 is 15.9x the card's 30-day mean ($52.10).",
        "It happened at night, at 23:00 hours.",
        "Category shopping_net is high-risk: 1.6% of its transactions were fraud.",
        "The card made 3 transactions in the hour before.",
    ]
    assert len(result["guidelines"]) > 0


def test_weak_case_recommends_verification(fake_model):
    weak = record(
        probability=0.6,
        hour=14.0,
        is_night=0.0,
        amount_ratio_30d=1.2,
        txn_count_1h=0.0,
        category_fraud_rate=0.002,
    )
    result = graph.review(weak)
    assert result["recommendation"] == graph.VERIFY
    assert len(result["facts"]) == 1


def test_chat_prompt_for_an_approved_transaction_says_why_it_went_through():
    approved = record(probability=0.03)
    approved["status"] = "approved"
    state = {"record": approved, "guidelines": [], "messages": []}

    context = prompts.chat_messages(state)[0]["content"]

    assert "status: approved" in context
    assert "0.03" in context
    assert "below the hold line of 0.50" in context
    assert "Why it was held" not in context


def test_chat_prompt_for_a_held_transaction_includes_the_review():
    held = record()
    held["review"] = {"explanation": "Three charges in an hour, 15.9x the usual amount."}
    state = {"record": held, "guidelines": [], "messages": []}

    context = prompts.chat_messages(state)[0]["content"]

    assert "Why it was held: Three charges in an hour, 15.9x the usual amount." in context


def test_review_ends_by_asking_the_admin_to_decide(fake_model):
    result = graph.review(record())
    assert result["card"]["options"][0]["action"] == "block"
    assert result["card"]["options"][0]["recommended"] is True


def test_chat_offers_a_decision_card_only_when_asked_for_an_action(fake_model):
    held = record()
    held["txn_id"] = "chat-card-test"

    asked = graph.chat(held, "Should I block the card?")
    assert asked["card"]["options"][0]["action"] == "block"

    # The card from the last turn must not come back on a plain question.
    plain = graph.chat(held, "Why was it held?")
    assert plain["card"] is None


def test_chat_offers_no_card_for_an_approved_transaction(fake_model):
    approved = record(probability=0.03)
    approved["status"] = "approved"
    approved["txn_id"] = "chat-approved-test"

    answer = graph.chat(approved, "Should I block the card?")
    assert answer["card"] is None


def test_chat_remembers_the_conversation(fake_model, monkeypatch):
    seen = []

    def remember_chat(messages):
        seen.append(messages)
        return f"reply {len(seen)}"

    monkeypatch.setattr(model, "chat", remember_chat)
    held = record()
    held["txn_id"] = "chat-memory-test"

    graph.chat(held, "Why was it held?")
    answer = graph.chat(held, "Should I block it?")

    assert answer["reply"] == "reply 2"
    second_call = [message["content"] for message in seen[1][1:]]
    assert second_call == ["Why was it held?", "reply 1", "Should I block it?"]

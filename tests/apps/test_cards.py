from apps.endpoints.v1.agent import cards


def actions(card):
    return [option["action"] for option in card["options"]]


def test_detect_intent_finds_the_action_the_admin_asks_about():
    assert cards.detect_intent("Should I block the card?") == "block"
    assert cards.detect_intent("Looks fine, release it") == "release"
    assert cards.detect_intent("Please unblock it") == "release"
    assert cards.detect_intent("How do I verify this with the customer?") == "request_verification"
    assert cards.detect_intent("Why was it held?") is None


def test_review_card_puts_the_recommended_action_first():
    block_card = cards.review_card("block")
    assert actions(block_card) == ["block", "request_verification", "release"]
    assert block_card["options"][0]["recommended"] is True
    assert block_card["options"][1]["recommended"] is False

    verify_card = cards.review_card("request_verification")
    assert actions(verify_card) == ["request_verification", "block", "release"]


def test_intent_card_can_be_dismissed():
    card = cards.intent_card("block", {"card_id": "card_0001"})
    assert actions(card) == ["block", "dismiss"]
    assert "card_0001" in card["question"]


def test_verification_card_asks_what_the_customer_said():
    card = cards.verification_card()
    assert actions(card) == ["release", "block"]

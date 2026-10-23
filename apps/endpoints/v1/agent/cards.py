"""Decision cards: the agent's way of asking the admin to approve an action in the chat.

The agent never acts on its own. A card lists the actions it suggests; nothing happens
until the admin presses one of them.
"""

LABELS = {
    "block": "Block card",
    "request_verification": "Request verification",
    "release": "Release",
    "dismiss": "Not now",
}

# Words in the admin's message that ask for an action. Release comes first so that
# "unblock" is read as a release, not a block.
INTENT_WORDS = {
    "release": ["release", "unblock", "let it through", "allow it", "approve it"],
    "request_verification": ["verify", "verification", "otp", "contact the customer"],
    "block": ["block", "freeze", "decline"],
}


def option(action, recommended=False):
    return {"action": action, "label": LABELS[action], "recommended": recommended}


def detect_intent(message):
    text = message.lower()
    for action, words in INTENT_WORDS.items():
        for word in words:
            if word in text:
                return action
    return None


def review_card(recommended_action):
    """The card that ends a review: the recommended action first, the others after it."""
    options = [option(recommended_action, recommended=True)]
    for action in ["block", "request_verification", "release"]:
        if action != recommended_action:
            options.append(option(action))
    return {"question": "Do you approve my recommendation?", "options": options}


def intent_card(action, record):
    questions = {
        "block": f"Block {record['card_id']} and decline this charge?",
        "request_verification": "Ask the customer to confirm this charge?",
        "release": "Release this charge?",
    }
    return {
        "question": questions[action],
        "options": [option(action, recommended=True), option("dismiss")],
    }


def verification_card():
    return {
        "question": "When the customer answers, what did they say?",
        "options": [
            {"action": "release", "label": "Customer confirmed: release", "recommended": False},
            {"action": "block", "label": "Customer denied: block card", "recommended": False},
        ],
    }

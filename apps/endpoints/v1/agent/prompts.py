REVIEW_SYSTEM = (
    "You are a fraud review assistant at a card issuer. A fraud model put a card "
    "transaction on hold. Explain to the admin in 3 to 5 short sentences why it was held. "
    "Use only the facts and guideline excerpts you are given and do not invent numbers. "
    "End with the recommended next step. The AI never blocks a card: a person decides."
)

CHAT_SYSTEM = (
    "You are a fraud review assistant. An admin is asking about one card transaction. "
    "Answer in at most 5 short sentences. Base your answer on the transaction, what the "
    "fraud model decided and the guideline excerpts. Name the guideline you follow. If the "
    "transaction is on hold and the admin asks you to act, say which button to press: "
    "Release, Request verification or Block. Never ask for a card number, PIN or CVV."
)


def guideline_text(guidelines):
    parts = []
    for guideline in guidelines:
        parts.append(f"[{guideline['doc_title']} / {guideline['title']}]\n{guideline['text']}")
    return "\n\n".join(parts)


def review_messages(state):
    record = state["record"]
    facts = "\n".join(f"- {fact}" for fact in state["facts"])
    user = (
        f"Transaction:\n{record['text']}\n\n"
        f"Facts:\n{facts}\n\n"
        f"Guidelines:\n{guideline_text(state['guidelines'])}\n\n"
        f"Recommended next step: {state['recommendation']}"
    )
    return [
        {"role": "system", "content": REVIEW_SYSTEM},
        {"role": "user", "content": user},
    ]


def model_decision(record):
    if record["status"] == "approved":
        return (
            f"The fraud model scored it {record['probability']:.2f}, below the hold line of "
            f"{record['threshold']:.2f}, so it was approved without a review."
        )
    review = record.get("review") or {}
    return f"Why it was held: {review.get('explanation', 'not reviewed yet')}"


def chat_messages(state, history_size=6):
    record = state["record"]
    context = (
        f"{CHAT_SYSTEM}\n\n"
        f"Transaction (status: {record['status']}):\n{record['text']}\n\n"
        f"{model_decision(record)}\n\n"
        f"Guidelines:\n{guideline_text(state['guidelines'])}"
    )
    messages = [{"role": "system", "content": context}]
    for message in state["messages"][-history_size:]:
        role = "user" if message.type == "human" else "assistant"
        messages.append({"role": role, "content": message.content})
    return messages

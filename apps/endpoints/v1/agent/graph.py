from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from apps.core import model
from apps.endpoints.v1.agent import cards, kb, prompts

BLOCK = "Block the card and re-verify the customer's identity (KYC) before any new transaction."
VERIFY = "Ask the customer to confirm this transaction, and release it if they do."


class ReviewState(TypedDict, total=False):
    record: dict
    facts: list[str]
    guidelines: list[dict]
    recommendation: str
    action: str
    explanation: str
    card: dict


class ChatState(TypedDict, total=False):
    record: dict
    messages: Annotated[list, add_messages]
    guidelines: list[dict]
    card: dict | None


# Review: facts and the recommendation come from code; the model only writes the explanation.


def gather_facts(state):
    record = state["record"]
    features = record["features"]
    facts = [
        f"The fraud model gave {record['probability']:.2f}; transactions at or above "
        f"{record['threshold']:.2f} are held."
    ]

    ratio = features["amount_ratio_30d"]
    if ratio is not None and ratio >= 3:
        facts.append(
            f"The amount ${record['amount']:.2f} is {ratio:.1f}x the card's 30-day mean "
            f"(${features['amount_mean_30d']:.2f})."
        )
    if features["is_night"] == 1:
        facts.append(f"It happened at night, at {int(features['hour']):02d}:00 hours.")
    if features["category_fraud_rate"] is not None and features["category_fraud_rate"] >= 0.01:
        facts.append(
            f"Category {record['category']} is high-risk: "
            f"{features['category_fraud_rate']:.1%} of its transactions were fraud."
        )
    if features["txn_count_1h"] >= 2:
        facts.append(
            f"The card made {int(features['txn_count_1h'])} transactions in the hour before."
        )
    if record["amount"] < 25 and features["txn_count_24h"] >= 3:
        facts.append("A small amount on a busy card can be a card-testing charge.")
    return {"facts": facts}


def find_guidelines(state):
    query = " ".join(state["facts"]) + " " + state["record"]["category"]
    return {"guidelines": kb.search(query, k=3)}


def strength(state):
    if state["record"]["probability"] >= 0.9 and len(state["facts"]) >= 3:
        return "strong"
    return "weak"


def recommend_block(state):
    return {"recommendation": BLOCK, "action": "block"}


def recommend_verify(state):
    return {"recommendation": VERIFY, "action": "request_verification"}


def explain(state):
    return {"explanation": model.chat(prompts.review_messages(state))}


def ask_for_decision(state):
    # Human in the loop: the review ends with a card the admin must answer.
    return {"card": cards.review_card(state["action"])}


review_builder = StateGraph(ReviewState)
review_builder.add_node("gather_facts", gather_facts)
review_builder.add_node("find_guidelines", find_guidelines)
review_builder.add_node("recommend_block", recommend_block)
review_builder.add_node("recommend_verify", recommend_verify)
review_builder.add_node("explain", explain)
review_builder.add_node("ask_for_decision", ask_for_decision)
review_builder.add_edge(START, "gather_facts")
review_builder.add_edge("gather_facts", "find_guidelines")
review_builder.add_conditional_edges(
    "find_guidelines", strength, {"strong": "recommend_block", "weak": "recommend_verify"}
)
review_builder.add_edge("recommend_block", "explain")
review_builder.add_edge("recommend_verify", "explain")
review_builder.add_edge("explain", "ask_for_decision")
review_builder.add_edge("ask_for_decision", END)
review_graph = review_builder.compile()


# Chat: one conversation per transaction, remembered by the checkpointer.


def retrieve(state):
    question = state["messages"][-1].content
    query = question + " " + state["record"]["category"]
    return {"guidelines": kb.search(query, k=2)}


def respond(state):
    reply = model.chat(prompts.chat_messages(state))
    # Clear the card from the last turn; offer_card sets a new one when it is asked for.
    return {"messages": [{"role": "assistant", "content": reply}], "card": None}


def wants_action(state):
    record = state["record"]
    if record["status"] not in ["held", "verification_requested"]:
        return "done"
    if cards.detect_intent(state["messages"][-2].content) is None:
        return "done"
    return "offer_card"


def offer_card(state):
    # The admin asked about an action: answer, then ask them to approve it with one press.
    action = cards.detect_intent(state["messages"][-2].content)
    return {"card": cards.intent_card(action, state["record"])}


chat_builder = StateGraph(ChatState)
chat_builder.add_node("retrieve", retrieve)
chat_builder.add_node("respond", respond)
chat_builder.add_node("offer_card", offer_card)
chat_builder.add_edge(START, "retrieve")
chat_builder.add_edge("retrieve", "respond")
chat_builder.add_conditional_edges(
    "respond", wants_action, {"offer_card": "offer_card", "done": END}
)
chat_builder.add_edge("offer_card", END)
chat_graph = chat_builder.compile(checkpointer=InMemorySaver())


def citations(guidelines):
    cited = []
    for guideline in guidelines:
        cited.append(
            {
                "doc": guideline["doc"],
                "doc_title": guideline["doc_title"],
                "title": guideline["title"],
                "text": guideline["text"],
                "score": guideline["score"],
            }
        )
    return cited


def review(record):
    result = review_graph.invoke({"record": record})
    return {
        "facts": result["facts"],
        "recommendation": result["recommendation"],
        "explanation": result["explanation"],
        "guidelines": citations(result["guidelines"]),
        "card": result["card"],
    }


def chat(record, message):
    config = {"configurable": {"thread_id": record["txn_id"]}}
    result = chat_graph.invoke(
        {"record": record, "messages": [{"role": "user", "content": message}]}, config
    )
    return {
        "reply": result["messages"][-1].content,
        "guidelines": citations(result["guidelines"]),
        "card": result.get("card"),
    }

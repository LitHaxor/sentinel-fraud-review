import math

import pandas as pd

from utils.llm import build_prompt
from utils.text import describe_gap, transaction_text


def row(**changes):
    values = {
        "time": pd.Timestamp("2020-06-21 23:14:05"),
        "merchant": "Kub-Mann",
        "category": "shopping_net",
        "amount": 829.19,
        "category_fraud_rate": 0.0159,
        "amount_mean_30d": 52.1,
        "amount_ratio_30d": 15.915,
        "txn_count_1h": 3,
        "txn_count_24h": 7,
        "seconds_since_last": 2700.0,
        "age": 45,
    }
    values.update(changes)
    return pd.Series(values)


def test_transaction_text():
    assert transaction_text(row()) == (
        "Amount: $829.19 at Kub-Mann, category shopping_net.\n"
        "When: Sunday at 23:14.\n"
        "Fraud rate for this category: 1.59%.\n"
        "Card's mean amount over the last 30 days: $52.10, so this is 15.9x the usual.\n"
        "Transactions on this card in the last hour: 3; in the last 24 hours: 7.\n"
        "Time since the card's previous transaction: 45 minutes.\n"
        "Customer age: 45."
    )


def test_first_transaction_on_a_card_says_there_is_no_history():
    text = transaction_text(row(amount_mean_30d=math.nan, seconds_since_last=math.nan))
    assert "No transactions on this card in the last 30 days." in text
    assert "This is the first transaction seen on this card." in text
    assert "usual" not in text


def test_describe_gap():
    assert describe_gap(600) == "10 minutes"
    assert describe_gap(5400) == "1.5 hours"
    assert describe_gap(3 * 86400) == "3.0 days"


def test_prompt_ends_with_the_question():
    assert build_prompt("Amount: $1.00.") == (
        "Amount: $1.00.\nIs this transaction fraud? Answer yes or no.\nAnswer:"
    )

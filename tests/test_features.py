import math

import pandas as pd

from utils.features import add_features, category_fraud_rates


def card_rows():
    return pd.DataFrame(
        {
            "time": pd.to_datetime(
                [
                    "2020-01-01 10:00",
                    "2020-01-01 10:30",
                    "2020-01-01 12:00",
                    "2020-02-15 23:30",
                    "2020-01-01 10:15",
                ]
            ),
            "card_id": ["card_0001", "card_0001", "card_0001", "card_0001", "card_0002"],
            "amount": [10.0, 20.0, 30.0, 300.0, 999.0],
            "category": ["home", "home", "shopping_net", "shopping_net", "home"],
            "city_pop": [1000, 1000, 1000, 1000, 100],
            "age": [40, 40, 40, 40, 30],
            "is_fraud": [0, 0, 0, 1, 0],
        }
    )


def card_one(df):
    return df[df["card_id"] == "card_0001"]


def test_category_fraud_rates_come_from_labels():
    assert category_fraud_rates(card_rows()) == {"home": 0.0, "shopping_net": 0.5}


def test_rows_come_back_sorted_by_time():
    out = add_features(card_rows(), {"home": 0.0, "shopping_net": 0.5})
    assert out["amount"].tolist() == [10.0, 999.0, 20.0, 30.0, 300.0]


def test_transaction_counts_only_look_at_earlier_rows_of_the_same_card():
    out = card_one(add_features(card_rows(), {}))
    assert out["txn_count_1h"].tolist() == [0, 1, 0, 0]
    assert out["txn_count_24h"].tolist() == [0, 1, 2, 0]


def test_amount_compared_with_the_cards_last_30_days():
    out = card_one(add_features(card_rows(), {}))
    means = out["amount_mean_30d"].tolist()
    assert math.isnan(means[0])
    assert means[1:3] == [10.0, 15.0]
    assert math.isnan(means[3])
    assert out["amount_ratio_30d"].tolist() == [1.0, 2.0, 2.0, 1.0]


def test_seconds_since_the_cards_previous_transaction():
    out = card_one(add_features(card_rows(), {}))
    gaps = out["seconds_since_last"].tolist()
    assert math.isnan(gaps[0])
    assert gaps[1:] == [1800.0, 5400.0, 45 * 86400 + 11.5 * 3600]


def test_time_and_category_features():
    out = card_one(add_features(card_rows(), {"home": 0.0, "shopping_net": 0.5}))
    assert out["hour"].tolist() == [10, 10, 12, 23]
    assert out["is_night"].tolist() == [0, 0, 0, 1]
    assert out["category_fraud_rate"].tolist() == [0.0, 0.0, 0.5, 0.5]

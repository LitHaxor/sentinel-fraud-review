import numpy as np
import pandas as pd

NIGHT_HOURS = [22, 23, 0, 1, 2, 3]

FEATURE_COLUMNS = [
    "amount",
    "log_amount",
    "hour",
    "is_night",
    "day_of_week",
    "age",
    "log_city_pop",
    "category_fraud_rate",
    "amount_mean_30d",
    "amount_ratio_30d",
    "txn_count_1h",
    "txn_count_24h",
    "seconds_since_last",
]


def category_fraud_rates(train):
    return train.groupby("category")["is_fraud"].mean().to_dict()


def add_card_history(df):
    # Windows are closed on the left, so a transaction never counts itself
    # and only sees the card's earlier transactions.
    df = df.sort_values("time", kind="stable", ignore_index=True)
    df["amount_mean_30d"] = np.nan
    df["txn_count_1h"] = 0.0
    df["txn_count_24h"] = 0.0
    df["seconds_since_last"] = np.nan

    for _, card in df.groupby("card_id"):
        amounts = card.set_index("time")["amount"]
        mean_30d = amounts.rolling("30D", closed="left").mean()
        count_1h = amounts.rolling("1h", closed="left").count().fillna(0)
        count_24h = amounts.rolling("24h", closed="left").count().fillna(0)
        gap = card["time"].diff().dt.total_seconds()

        df.loc[card.index, "amount_mean_30d"] = mean_30d.to_numpy()
        df.loc[card.index, "txn_count_1h"] = count_1h.to_numpy()
        df.loc[card.index, "txn_count_24h"] = count_24h.to_numpy()
        df.loc[card.index, "seconds_since_last"] = gap.to_numpy()

    df["txn_count_1h"] = df["txn_count_1h"].astype(int)
    df["txn_count_24h"] = df["txn_count_24h"].astype(int)
    return df


def add_features(df, category_rates):
    df = add_card_history(df)
    df["log_amount"] = np.log10(df["amount"])
    df["hour"] = df["time"].dt.hour
    df["is_night"] = df["hour"].isin(NIGHT_HOURS).astype(int)
    df["day_of_week"] = df["time"].dt.day_of_week
    df["log_city_pop"] = np.log10(df["city_pop"])
    df["category_fraud_rate"] = df["category"].map(category_rates)
    # A card with no transactions in the last 30 days has nothing to compare against.
    df["amount_ratio_30d"] = (df["amount"] / df["amount_mean_30d"]).fillna(1.0)
    return df

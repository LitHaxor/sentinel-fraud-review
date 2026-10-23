from pathlib import Path

import pandas as pd

PERSONAL_COLUMNS = ["cc_num", "first", "last", "street", "dob", "job"]

CLEAN_COLUMNS = [
    "txn_id",
    "time",
    "card_id",
    "merchant",
    "category",
    "amount",
    "gender",
    "age",
    "city",
    "state",
    "zip",
    "lat",
    "long",
    "city_pop",
    "merch_lat",
    "merch_long",
    "is_fraud",
    "file",
]


def load_raw(raw_dir):
    raw_dir = Path(raw_dir)
    dates = ["trans_date_trans_time", "dob"]

    train = pd.read_csv(raw_dir / "fraudTrain.csv", index_col=0, parse_dates=dates)
    test = pd.read_csv(raw_dir / "fraudTest.csv", index_col=0, parse_dates=dates)
    train["file"] = "train"
    test["file"] = "test"

    return pd.concat([train, test], ignore_index=True)


def card_ids(cc_num):
    ids = {}
    for number, card in enumerate(sorted(cc_num.unique()), start=1):
        ids[card] = f"card_{number:04d}"
    return cc_num.map(ids)


def clean(df):
    # Pass train and test together, so a card gets the same ID in both.
    df = df.copy()
    df["merchant"] = df["merchant"].str.removeprefix("fraud_")
    df["card_id"] = card_ids(df["cc_num"])
    df["age"] = ((df["trans_date_trans_time"] - df["dob"]).dt.days / 365.25).astype(int)
    df = df.rename(
        columns={"trans_num": "txn_id", "trans_date_trans_time": "time", "amt": "amount"}
    )
    df = df.sort_values("time", kind="stable", ignore_index=True)
    return df[CLEAN_COLUMNS]


def save(df, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    train = df[df["file"] == "train"].drop(columns="file")
    test = df[df["file"] == "test"].drop(columns="file")
    train.to_parquet(out_dir / "train.parquet", index=False)
    test.to_parquet(out_dir / "test.parquet", index=False)

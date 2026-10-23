import pandas as pd

from utils.datacleaner import PERSONAL_COLUMNS, clean, load_raw, save


def raw_rows():
    return pd.DataFrame(
        {
            "trans_date_trans_time": pd.to_datetime(
                ["2020-06-22 10:00", "2020-01-05 09:00", "2020-07-01 23:30"]
            ),
            "cc_num": [4444, 1111, 1111],
            "merchant": ["fraud_Kub-Mann", "fraud_Rippin, Kub and Mann", "Lind-Buckridge"],
            "category": ["misc_net", "grocery_pos", "travel"],
            "amt": [4.97, 107.23, 900.0],
            "first": ["Ann", "Bob", "Bob"],
            "last": ["Lee", "Ray", "Ray"],
            "gender": ["F", "M", "M"],
            "street": ["1 A St", "2 B St", "2 B St"],
            "city": ["Xville", "Yton", "Yton"],
            "state": ["NC", "WA", "WA"],
            "zip": [28654, 99160, 99160],
            "lat": [36.0, 48.8, 48.8],
            "long": [-81.1, -118.2, -118.2],
            "city_pop": [3495, 149, 149],
            "job": ["Chef", "Pilot", "Pilot"],
            "dob": pd.to_datetime(["1990-01-01", "1980-03-01", "1980-03-01"]),
            "trans_num": ["t1", "t2", "t3"],
            "unix_time": [1, 2, 3],
            "merch_lat": [36.1, 48.9, 49.0],
            "merch_long": [-81.2, -118.3, -118.1],
            "is_fraud": [0, 0, 1],
            "file": ["test", "train", "test"],
        }
    )


def test_rows_are_sorted_by_time():
    out = clean(raw_rows())
    assert out["txn_id"].tolist() == ["t2", "t1", "t3"]


def test_fraud_prefix_is_stripped():
    out = clean(raw_rows())
    assert out["merchant"].tolist() == ["Rippin, Kub and Mann", "Kub-Mann", "Lind-Buckridge"]


def test_same_card_gets_same_id_in_train_and_test():
    out = clean(raw_rows())
    assert out["card_id"].tolist() == ["card_0001", "card_0002", "card_0001"]


def test_age_is_whole_years_at_transaction_time():
    out = clean(raw_rows())
    assert out["age"].tolist() == [39, 30, 40]


def test_personal_columns_and_unix_time_are_dropped():
    out = clean(raw_rows())
    for column in PERSONAL_COLUMNS + ["unix_time"]:
        assert column not in out.columns


def test_save_writes_train_and_test_parquet(tmp_path):
    save(clean(raw_rows()), tmp_path)

    train = pd.read_parquet(tmp_path / "train.parquet")
    test = pd.read_parquet(tmp_path / "test.parquet")

    assert train["txn_id"].tolist() == ["t2"]
    assert test["txn_id"].tolist() == ["t1", "t3"]
    assert "file" not in train.columns


def test_load_raw_reads_both_csvs(tmp_path):
    raw = raw_rows()
    raw[raw["file"] == "train"].drop(columns="file").to_csv(tmp_path / "fraudTrain.csv")
    raw[raw["file"] == "test"].drop(columns="file").to_csv(tmp_path / "fraudTest.csv")

    loaded = load_raw(tmp_path)

    assert loaded["trans_num"].tolist() == ["t2", "t1", "t3"]
    assert loaded["file"].tolist() == ["train", "test", "test"]
    assert loaded["trans_date_trans_time"].dtype.kind == "M"
    assert loaded["dob"].dtype.kind == "M"

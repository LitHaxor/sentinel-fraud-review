from pathlib import Path

import pandas as pd

from utils.datacleaner import PERSONAL_COLUMNS
from utils.text import transaction_text

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "evals" / "golden" / "transactions.jsonl"


def load_golden():
    golden = pd.read_json(GOLDEN, lines=True)
    golden["time"] = pd.to_datetime(golden["time"])
    return golden


def test_golden_set_is_balanced_and_split_by_card():
    golden = load_golden()
    assert len(golden) == 500
    assert golden["is_fraud"].sum() == 250
    assert golden["txn_id"].is_unique

    dev_cards = set(golden["card_id"][golden["split"] == "dev"])
    holdout_cards = set(golden["card_id"][golden["split"] == "holdout"])
    assert dev_cards.isdisjoint(holdout_cards)


def test_golden_set_has_no_personal_fields():
    golden = load_golden()
    for column in PERSONAL_COLUMNS:
        assert column not in golden.columns
    assert not golden["merchant"].str.startswith("fraud_").any()


def test_text_format_has_not_changed():
    # The model was fine-tuned on this exact text. Changing the format means retraining.
    golden = load_golden()
    for _, row in golden.iterrows():
        assert transaction_text(row) == row["text"]

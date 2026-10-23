import json

import pytest
from sklearn.metrics import precision_score, recall_score, roc_auc_score

from tests.test_golden_data import ROOT, load_golden
from utils.llm import fraud_probability, load

pytestmark = pytest.mark.golden


def test_fine_tuned_model_passes_the_golden_gate():
    best = json.loads((ROOT / "models" / "best.json").read_text())
    gate = best["gate"]
    golden = load_golden()
    holdout = golden[golden["split"] == "holdout"]

    tokenizer, model = load(best["base_model"], ROOT / best["adapter"])
    probabilities = fraud_probability(tokenizer, model, holdout["text"].tolist())
    flagged = [probability >= best["threshold"] for probability in probabilities]

    auc = roc_auc_score(holdout["is_fraud"], probabilities)
    recall = recall_score(holdout["is_fraud"], flagged)
    precision = precision_score(holdout["is_fraud"], flagged)
    print(f"\n{best['name']}: AUC {auc:.3f}, recall {recall:.3f}, precision {precision:.3f}")

    assert auc >= gate["min_holdout_auc"]
    assert recall >= gate["min_holdout_recall"]
    assert precision >= gate["min_holdout_precision"]

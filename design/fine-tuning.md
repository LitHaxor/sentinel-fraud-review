# How the fine-tuning was designed

**Question:** can a small open language model learn to flag card fraud from a plain-text description of a transaction, and what does that cost compared with a classical model?

**Answer:** yes. All three small models learned it in one pass over 8,000 examples. The best LLM reached a test AUC of 0.987, but gradient boosting on the same data reached 0.997 in under a second. The LLM earns its place because the same model also writes the review notes and chats (see [agents.md](agents.md)).

Everything here is in `notebooks/3.Finetune_llm.ipynb`, with the shared helpers in `src/utils/text.py` and `src/utils/llm.py`.

## 1. Turn each transaction into text

The model reads a short description built from the transaction and its card history (`src/utils/text.py`):

```
Amount: $1128.26 at Kuhic LLC, category shopping_net.
When: Sunday at 23:21.
Fraud rate for this category: 1.76%.
Card's mean amount over the last 30 days: $78.08, so this is 14.5x the usual.
Transactions on this card in the last hour: 1; in the last 24 hours: 3.
Time since the card's previous transaction: 43 minutes.
Customer age: 26.
```

- **Earlier transactions only.** Every history number is computed from the card's earlier transactions (see [models-and-benchmarks.md](models-and-benchmarks.md#features)), so the model never sees the future. The same code runs in the live app.
- **Category fraud rates** come from the training labels only.
- **Left out:**
  - name, street, date of birth, job and card number (dropped during cleaning);
  - gender (a protected attribute, kept in the data but never written into the text);
  - the `fraud_` prefix the source data put on every merchant name.

## 2. Ask a yes/no question and read two numbers

The prompt is the text, then `Is this transaction fraud? Answer yes or no.`, then `Answer:`.

Instead of generating an answer, the model runs once, and we read the scores it gives to the next word being " no" or " yes" (`answer_logits` in `src/utils/llm.py`). A softmax over those two scores gives the fraud probability.

Why this way:
- **One forward pass per transaction,** and only the last position is computed (`logits_to_keep=1`). Fast enough to score a live stream.
- **A real probability,** so the hold line can be tuned without retraining.
- **Nothing to parse.** The model can't answer in an unexpected format.

Batches are padded on the left, so the last position is always the answer slot.

## 3. Training data

- **Balanced:** 4,000 fraud and 4,000 legit transactions from the train file, shuffled (`TRAIN_PER_CLASS = 4000`, seed 0).
- **Why balanced:** the real fraud rate is 0.58% in train, which would give the model too little fraud to learn from. The cost is that the raw probability isn't the real-world chance of fraud, so the threshold is chosen separately on held-out data (step 5).

## 4. Models and LoRA settings

| Candidate | Size | Why it was in the race |
|---|---|---|
| `HuggingFaceTB/SmolLM2-360M-Instruct` | 360M | the smallest capable instruct model |
| `Qwen/Qwen2.5-0.5B-Instruct` | 0.5B | small, strong for its size |
| `Qwen/Qwen2.5-1.5B-Instruct` | 1.5B | three times larger, to see whether size buys accuracy |

All three are trained the same way, with LoRA through `peft`:

| Setting | Value |
|---|---|
| LoRA rank / alpha | 16 / 32 |
| Layers adapted | attention projections `q_proj`, `k_proj`, `v_proj`, `o_proj` |
| Optimizer | AdamW, learning rate 2e-4 |
| Batch size | 16 |
| Passes over the data | 1 (500 steps) |
| Loss | cross-entropy over the two answer scores, " no" and " yes" |
| Precision and device | bfloat16 on the Mac's GPU (MPS); float32 on CPU |

LoRA trains a small add-on (the adapter) instead of the whole model. The chosen adapter is 8.3 MB, small enough to commit, and the base model is downloaded from Hugging Face. The training loss falls from 0.7 or more to about 0.15 for all three.

## 5. Choose a threshold, then score

- **Threshold:** the one with the best F1 on the golden dev split, searched from 0.05 to 0.95 in steps of 0.05.
- **Scoring:** on the golden holdout and on a larger test set at the real mix. See [models-and-benchmarks.md](models-and-benchmarks.md#how-models-are-evaluated) for how those sets are built.

## 6. Results

| Model | Test AUC | Fraud caught | Legit flagged | Training | Per transaction |
|---|---|---|---|---|---|
| Gradient boosting (baseline) | **0.997** | **97.2%** | **2.1%** | under 1 s | 0.002 ms |
| SmolLM2-360M + LoRA | 0.971 | 89.4% | 5.6% | 6.9 min | 23 ms |
| **Qwen2.5-0.5B + LoRA** (used by the app) | 0.987 | 95.0% | 6.0% | 6.3 min | 22 ms |
| Qwen2.5-1.5B + LoRA | 0.986 | 94.2% | 5.8% | 20.0 min | 77 ms |

What the numbers say:
- **Size didn't help.** The 1.5B model is three times larger and 3.5 times slower, with no gain over the 0.5B.
- **The classical baseline wins as a pure scorer.** That's expected on tabular features. The LLM is here because one model both scores and explains.
- **The F1-best thresholds hold too much real traffic.** At the real fraud rate (0.39%), flagging 6% of legit transactions means only about 6 in 100 holds are real fraud. That's why notebook 4 set a separate hold line for the live app (0.55, see [models-and-benchmarks.md](models-and-benchmarks.md#the-live-hold-line)).

## 7. What the app uses

The LLM with the best test AUC is written to `models/best.json`:

```json
{
  "name": "qwen2.5-0.5b",
  "base_model": "Qwen/Qwen2.5-0.5B-Instruct",
  "adapter": "models/adapters/qwen2.5-0.5b",
  "threshold": 0.15,
  "hold_threshold": 0.55,
  "gate": {"min_holdout_auc": 0.93, "min_holdout_recall": 0.84, "min_holdout_precision": 0.82}
}
```

- **Thresholds:** `threshold` is the F1-best line from notebook 3, which the CI gate uses so results stay comparable. `hold_threshold` is the live hold line from notebook 4.
- **Adapter on and off:** the app loads the base model plus the adapter once. Scoring uses the adapter; review notes and chat switch it off, so the base model writes in its normal voice (`model.disable_adapter()` in `llm.chat`).
- **CI gate:** the golden check (`make golden`, and the second CI job) scores the golden holdout on CPU and fails below the gate. The gate sits a little under what the model scored on the Mac, because CPU float32 gives slightly different numbers. The last run scored AUC 0.985, recall 0.947 and precision 0.928.
- **What's committed:** only the chosen adapter. `.gitignore` keeps the other two out.

## Reproduce it

```bash
make init                                   # venv + dataset
# run notebooks 1 and 2 (they write datasets/clean and datasets/features)
# run notebooks/3.Finetune_llm.ipynb        # ~35 minutes on an Apple Silicon Mac for all three
make golden                                 # check the chosen adapter against its gate
```

Notebook 3 overwrites `models/best.json`, the adapters and `evals/results/finetune.csv`.

## Limits

- **Synthetic data** (Sparkov). Fraud patterns are cleaner than in real card data, so real-world numbers would be lower.
- **One training pass and one seed.** No hyperparameter search, and no repeated runs to measure variance.
- **The thresholds are tuned on small sets:** 300 transactions for the F1 line, and one test file for the hold line.

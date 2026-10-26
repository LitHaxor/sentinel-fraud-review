# How the models are designed and benchmarked

This covers the data, the features every model uses, how models are compared, the results, how the live hold line was set, and the check that guards the chosen model in CI. The notebooks hold the full working:

| Notebook | Question |
|---|---|
| `1.EDA` | Does the data match its description? What separates fraud? What must be cleaned? |
| `2.Feature_extraction_eda` | Which features can be built from what was known at the time? Are outliers fraud? |
| `3.Finetune_llm` | Can small LLMs learn the task, and how do they compare with a classical model? (details in [fine-tuning.md](fine-tuning.md)) |
| `4.Live_tuning` | Which hold line suits live traffic? Do the review notes stick to the facts? |

## The data

[Sparkov card transactions](https://www.kaggle.com/datasets/kartik2112/fraud-detection): synthetic data under the CC0-1.0 licence, downloaded by `make init` into `datasets/` (gitignored; raw data is never committed).

| | Train | Test |
|---|---|---|
| Rows | 1,296,675 | 555,719 |
| Dates | 2019-01-01 to 2020-06-21 | 2020-06-21 to 2020-12-31 |
| Fraud rate | 0.58% | 0.39% |

There are 999 cards and 693 merchants, with no missing values or duplicates. The test file starts right after train ends, so the split is by time: models are scored on the future.

What separates fraud, from notebook 1:
- **Amount:** the median fraud is $390, against $47 for legit. Fraud never goes above $1,376.
- **Hour:** about 2.6% fraud from 22:00 to 23:59 and 1.3% from 00:00 to 03:59, against about 0.1% the rest of the day.
- **Category:** `shopping_net` (1.6%), `misc_net` (1.3%) and `grocery_pos` (1.3%) are highest.
- **Bursts:** each card is hit once, in a burst, with a median of 10 fraud transactions over 1.9 days.
- **Weak or none:** age, gender, city population, and the distance from customer to merchant. Sparkov places merchants at random near home, so distance carries no signal.

### Cleaning

`src/utils/datacleaner.py`:
- **Merchant names:** every one, fraud or legit, starts with `fraud_`, which would leak the label to a language model. The prefix is stripped; all 693 merchants stay distinct.
- **Personal fields:** card numbers become `card_0001` to `card_0999`. Name, street, date of birth, job and card number are dropped; age is computed.
- **`unix_time`** sits about 7 years off the timestamp, so it's dropped.

## Features

13 features, all built from what was known when each transaction happened (`src/utils/features.py`, the same code the live app runs):

| Feature | Meaning |
|---|---|
| `amount`, `log_amount` | the charge, and its log |
| `hour`, `is_night`, `day_of_week` | when it happened; night is 22:00 to 03:59 |
| `age`, `log_city_pop` | the customer's age and town size |
| `category_fraud_rate` | the category's fraud rate in the **training** labels only |
| `amount_mean_30d`, `amount_ratio_30d` | the card's mean over the previous 30 days, and how many times that this charge is |
| `txn_count_1h`, `txn_count_24h` | the card's transactions in the previous hour and day |
| `seconds_since_last` | time since the card's previous transaction |

The history windows use pandas rolling windows that exclude the current row (`closed="left"`), so a transaction never sees itself or the future.

What notebook 2 found:
- **Outliers are where the fraud is, so they stay in.** Amounts above $193 are 5.1% of rows but hold 75.8% of fraud. Amounts above 2.9× the card's 30-day mean hold 60.7%. Five or more transactions in the previous hour: 21.5% fraud.
- **Correlations look small but aren't.** The largest correlation with fraud is `is_night` at 0.104, because fraud is so rare: even a perfect ranking would score only about 0.12 Spearman. The bucket tables in the notebook show the real effect sizes.

## Models tried

| Model | Where | Role |
|---|---|---|
| PCA + SVM | notebook 1 | exploration: is fraud separable in a few directions? |
| Gradient boosting (`HistGradientBoostingClassifier`) | notebook 3 | the classical baseline, on the 13 features |
| SmolLM2-360M, Qwen2.5-0.5B, Qwen2.5-1.5B with LoRA | notebook 3 | the language models, on the transaction text ([fine-tuning.md](fine-tuning.md)) |

PCA and SVM, from notebook 1:
- On all numeric features, the first two components are geography (latitude and longitude) and don't separate fraud (AUC 0.51).
- Without the coordinates, an SVM on two components reaches AUC 0.829. That's no better than the amount alone (0.834).
- The same SVM on all five features reaches 0.963. Fraud is separable, just not in the directions PCA picks.

## How models are evaluated

**The golden dataset** (`evals/golden/transactions.jsonl`, committed):
- 250 fraud and 250 legit transactions from the test file, with their features and text.
- Cards are split 60/40 into dev and holdout, so one card's fraud burst never lands in both:
  - dev: 300 transactions (155 fraud), used only to choose thresholds;
  - holdout: 200 transactions (95 fraud), used for reporting and the CI gate.
- `tests/test_golden_data.py` checks its size, balance, card split and text.

**A larger test set at the real mix:** all 2,145 frauds in the test file plus 5,000 random legit ones. Recall and the share of legit transactions flagged don't depend on how much fraud is in the sample, so sampling the legit rows doesn't bias them.

**Metrics:**
- AUC: how well the model ranks fraud above legit, whatever the threshold;
- recall: the share of fraud caught;
- "legit flagged": the share of legit transactions held, which is the cost to customers and analysts;
- holdout precision: reported but optimistic, because the holdout is balanced.

**Threshold:** the best F1 on golden dev, from 0.05 to 0.95 in steps of 0.05, chosen separately for each model.

## Results

| Model | Threshold | Holdout AUC | Holdout precision | Holdout recall | Test AUC | Fraud caught (test) | Legit flagged (test) | Per transaction |
|---|---|---|---|---|---|---|---|---|
| Gradient boosting | 0.50 | 0.995 | 0.948 | 0.968 | **0.997** | **97.2%** | **2.1%** | 0.002 ms |
| SmolLM2-360M | 0.50 | 0.967 | 0.905 | 0.905 | 0.971 | 89.4% | 5.6% | 23 ms |
| **Qwen2.5-0.5B** (app) | 0.15 | 0.985 | 0.928 | 0.947 | 0.987 | 95.0% | 6.0% | 22 ms |
| Qwen2.5-1.5B | 0.35 | 0.989 | 0.919 | 0.958 | 0.986 | 94.2% | 5.8% | 77 ms |

Source: `evals/results/finetune.csv`, written by notebook 3. Times were measured on an Apple Silicon Mac's GPU.

Reading it:
- **Gradient boosting is the best scorer** on every test measure and is about 10,000 times faster.
- **Qwen2.5-0.5B is the best language model.** It has the highest test AUC among them, it's among the fastest, and the 1.5B gives nothing for three times the size.
- **The app uses the 0.5B anyway,** because one model both scores transactions and writes the review notes and chat ([agents.md](agents.md)).

## The live hold line

The F1-best threshold (0.15) held about one in four legit transactions on the live stream at night. Notebook 4 replaced it with a line set by a false-alarm budget: the lowest threshold that flags at most 2% of legit test transactions.

| Hold line | Fraud caught | Legit flagged | Holds that are real fraud, at the 0.39% real rate |
|---|---|---|---|
| 0.15 (F1-best) | 95.0% | 6.0% | 5.8% |
| **0.55** (app) | 89.0% | 1.9% | 15.2% |

The app holds at 0.55 (`hold_threshold` in `models/best.json`). The CI gate keeps 0.15, so the gate stays comparable with notebook 3.

On the live Faker stream, which runs mostly at night:
- **Injected fraud:** all of it was held in two runs (11 of 11 and 7 of 7).
- **Legit:** about 12% was held (12 of 99 and 13 of 104). These are night-time amounts the generator draws that look like the training data's fraud: $260 to $520 at 3 to 7 times the card's usual, or $10 to $24 card-testing-sized charges.

These are small samples from a synthetic stream; treat them as a sanity check, not a benchmark.

## Review notes

The agent's notes are checked separately, for invented numbers and unsupported "high-risk" claims. The results are in [agents.md](agents.md#how-well-it-works).

## The CI gate

Every push runs the CI/CD workflow (`.github/workflows/ci.yml`). Two of its jobs guard the model:

1. **Tests and coverage:** the unit, app and infrastructure tests, with a coverage gate of 88%. The app tests use a fake model, and AWS is faked with moto.
2. **Golden model gate:** downloads the base model, loads the committed adapter on CPU, scores the golden holdout, and fails unless AUC ≥ 0.93, recall ≥ 0.84 and precision ≥ 0.82 (`gate` in `models/best.json`, `tests/test_golden_eval.py`).

After both pass, the Docker job packages the same adapter into the model bundle image and checks that it scores a transaction inside the container. A version tag publishes that image.

The gate sits a little below the model's own scores, because CI runs on CPU in float32 rather than the Mac's GPU in bfloat16. The last run scored AUC 0.985, recall 0.947 and precision 0.928. Run it locally with `make golden`.

## Re-run the benchmark

```bash
make init          # venv and dataset
# run notebooks 1 -> 4 in order; each writes what the next one reads
make golden        # the chosen model against its gate
make test          # everything else
```

## Caveats

- **Synthetic data.** Sparkov's fraud patterns are cleaner than real card fraud, so expect lower numbers on real data.
- **Single runs, one seed.** No confidence intervals.
- **Small sets for some numbers.** The golden holdout has 200 rows, and the note check 12 cases.
- **Time-based split, but no drift test.** The test file covers half a year right after training.

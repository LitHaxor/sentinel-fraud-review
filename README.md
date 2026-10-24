# Fraud review: a fine-tuned small LLM and an agent on a live card stream

A demo of card-fraud triage. A stream of fake card transactions runs through a small LLM fine-tuned to flag fraud. Suspicious transactions are held, a LangGraph agent explains why from facts computed in code and a set of review guidelines, and an admin chats with the agent and decides: release, request verification, or block. The AI never blocks a card by itself.

Data: [Sparkov card transactions](https://www.kaggle.com/datasets/kartik2112/fraud-detection) (synthetic, CC0-1.0). The guidelines in `apps/kb/guidelines` are fictional.

## How it works

```
Faker stream ──> card history features ──> transaction as text ──> Qwen2.5-0.5B + LoRA adapter
                 (src/utils/features.py)   (src/utils/text.py)      "fraud? yes / no" (src/utils/llm.py)
                                                                          │
                                       below the hold line: approved      │ at or above: held
                                                                          v
              LangGraph review: facts in code ─> guideline search ─> block or verify? ─> note written by the model
                                                                          │                ─> decision card
              UI over a websocket: a searchable, sortable table of the live stream and a chat with the agent.
              The agent posts its review and a decision card; you approve, pick another action, or ask first.
```

The agent never acts by itself. Every action is a card in the chat that a person has to press: the review ends with one (recommended action first), asking "should I block it?" in the chat gets one, and requesting verification is followed by one that asks what the customer said.

## Quick start

Needs Python 3.12 (pinned in `.python-version`) and [uv](https://docs.astral.sh/uv/).

```bash
make init     # .venv, requirements, the Kaggle dataset into datasets/ (ignored by git)
make serve    # http://localhost:8000
```

The app downloads the base model from Hugging Face on first start, then streams a transaction every 2 seconds (`STREAM_INTERVAL_SECONDS`). Set `STREAM_ON_START=false` to start it from the UI instead. All state is in memory, so a restart starts from an empty screen.

## Notebooks

| Notebook | What it answers |
|---|---|
| `1.EDA` | Does the data match its description? What separates fraud? Cleaning: strip the `fraud_` prefix from merchant names, pseudonymous card IDs, drop personal fields. PCA and an SVM. |
| `2.Feature_extraction_eda` | Card-history features from earlier transactions only. Outliers (where most of the fraud is) and correlations. |
| `3.Finetune_llm` | Fine-tunes three small LLMs with LoRA, compares them with gradient boosting, builds the golden dataset, picks the model for the app. |
| `4.Live_tuning` | A hold threshold for live traffic, and whether the review notes stick to the facts. |

Run them in order after `make init`; each one writes the files the next one reads.

## Results

From notebook 3 (test file: all 2,145 frauds and 5,000 random legit transactions; thresholds picked on the golden dev split):

| Model | Test AUC | Fraud caught | Legit flagged | Training | Per transaction |
|---|---|---|---|---|---|
| Gradient boosting (baseline) | 0.997 | 97.2% | 2.1% | under 1 s | 0.002 ms |
| SmolLM2-360M + LoRA | 0.971 | 89.4% | 5.6% | 6.9 min | 23 ms |
| **Qwen2.5-0.5B + LoRA** (used by the app) | 0.987 | 95.0% | 6.0% | 6.3 min | 22 ms |
| Qwen2.5-1.5B + LoRA | 0.986 | 94.2% | 5.8% | 20.0 min | 77 ms |

From notebook 4: the app holds at 0.55, which flags 1.9% of legit transactions and still catches 89.0% of fraud.

What this means:

- A small LLM learns the task from plain text, but gradient boosting on the same features is still the better scorer. The LLM earns its place here because the same model also writes the review notes and chats.
- The 0.5B model's review notes are not reliable: in notebook 4 it called a category high-risk without a supporting fact in 6 of 12 notes. The UI shows the facts from code next to every note and labels the note as AI-written. The 1.5B model wrote notes that matched the facts.
- On the live Faker stream, which runs mostly at night, all injected fraud was held, but so were about 12% of legit transactions: night-time amounts the generator draws that match the training data's fraud patterns ($260 to $520 at 3 to 7 times the card's usual, or $10 to $24 card-testing-sized charges).

## Layout

```
apps/                         FastAPI app
  main.py                     app, static files, stream on startup
  configs.py                  paths and settings
  core/                       model.py (the one loaded model), state.py (memory and websocket clients)
  endpoints/base.py           /api
  endpoints/v1/base.py        /api/v1, /api/v1/health
  endpoints/v1/transactions/  routers, schemas, service: the scoring pipeline, decisions, chat
  endpoints/v1/stream/        Faker generator and the stream loop
  endpoints/v1/agent/         LangGraph graphs, prompts, guideline search, decision cards
  endpoints/v1/live/          the websocket
  kb/guidelines/              fictional review guidelines (KYC, verification, patterns, ...)
  static/public/              index.html and app.js (Tailwind, IBM Plex, Phosphor icons from CDNs)
src/utils/                    datacleaner, features, text, llm: shared by notebooks, app and tests
notebooks/                    1 to 4
models/best.json              the chosen model, its thresholds and its CI gate
models/adapters/qwen2.5-0.5b  the LoRA adapter the app uses
evals/golden/                 golden dataset: 250 fraud and 250 legit test transactions, split by card
evals/results/                notebook 3 results
tests/                        unit tests, app tests (fake model), golden tests
```

## Development

```bash
make test      # unit and app tests; the app tests use a fake model
make golden    # scores the golden holdout with the real model against the gate in models/best.json
make format    # black and ruff --fix
make lint      # black --check and ruff
```

CI (`.github/workflows/ci.yml`) runs two jobs on every push: lint and tests, then the golden gate on CPU, which downloads the base model.

## AWS on LocalStack and OrbStack

The same app can run as a container on OrbStack's Kubernetes, with S3, DynamoDB and Kinesis from [LocalStack](https://www.localstack.cloud/) instead of memory:
- S3 holds the model files;
- DynamoDB holds the transactions, decisions, chats and card history;
- Kinesis carries the stream, keyed by card.

One Pulumi program in `infra/` creates all of it. Its `aws` stack is the same code for real AWS, written and tested but not deployed.

```
OrbStack
├── LocalStack container :4566          S3, DynamoDB, Kinesis   (make localstack-up)
└── Kubernetes, context orbstack, namespace fraud
    └── fraud-review pod  ── http://localhost:8080             (make image infra-up)
```

You need:
- a free LocalStack account, with its auth token in `LOCALSTACK_AUTH_TOKEN` or in `.env` (gitignored);
- OrbStack's Kubernetes turned on (`orb config set k8s.enable true`);
- the base model in the Hugging Face cache (run `make serve` once).

```bash
make localstack-up      # start LocalStack (refuses without the token)
make image              # build fraud-review:<git sha> on OrbStack's Docker
make infra-up           # pulumi refresh + up on the local stack
make k8s-status         # kubectl --context orbstack -n fraud get pods,svc
make infra-down localstack-down
```

What to know:
- **Guards.**
  - Every `kubectl` and Pulumi run names the `orbstack` context. `infra/guards.py` refuses when that context or LocalStack is missing.
  - The local stack uses LocalStack's fake keys, never an AWS profile.
  - `make infra-aws-preview` refuses unless `AWS_PROFILE` is set, isn't `default`, and `CONFIRM_REAL_AWS=yes`.
  - Pulumi's default providers are turned off, so nothing can fall back to another cluster or profile.
- **State.** Pulumi keeps its state in `infra/.pulumi-state/` (gitignored), never in Pulumi Cloud.
- **What survives.** The feed survives app and pod restarts, because it's in DynamoDB. It does not survive a LocalStack restart: the free plan keeps no state, so `make infra-up` recreates everything, including re-uploading the ~950 MB model.
- **Speed.** The pod runs the model on CPU, without the Mac's GPU, so scoring and chat replies are slower than `make serve`.
- **Real AWS.** The `aws` stack expects an existing EKS cluster. It adds an image registry, a least-privilege role for the pod, and a monthly budget alarm. Its load balancer is internal, because the app has no login.

## API

| Method | Path | |
|---|---|---|
| GET | `/api/v1/health` | model name and hold threshold |
| GET | `/api/v1/transactions?limit=100` | newest first |
| POST | `/api/v1/transactions` | score one transaction by hand |
| GET | `/api/v1/transactions/{id}` | one transaction, with its review and chat |
| POST | `/api/v1/transactions/{id}/decision` | `release`, `request_verification` or `block` |
| POST | `/api/v1/transactions/{id}/chat` | ask the agent about any transaction; may return a decision card |
| POST | `/api/v1/transactions/{id}/chat/{index}/answer` | press an option on the decision card at that chat position (or `dismiss`) |
| GET, POST | `/api/v1/stream`, `/api/v1/stream/start`, `/api/v1/stream/stop` | the Faker stream |
| WS | `/api/v1/ws` | live events: transaction, review, status, chat |

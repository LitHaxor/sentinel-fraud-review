# Fraud review: a fine-tuned small LLM and an agent on a live card stream

A working demo of card-fraud triage:
1. A stream of fake card transactions is scored by a small language model fine-tuned to flag fraud.
2. Suspicious transactions are held.
3. A LangGraph agent explains each hold from facts computed in code and a set of review guidelines.
4. A person chats with the agent and decides: release, request verification, or block. **The AI never acts by itself.**

The same app can run in one process on a laptop, or as a container on Kubernetes with S3, DynamoDB and Kinesis, from infrastructure code that also targets real AWS.

Data: [Sparkov card transactions](https://www.kaggle.com/datasets/kartik2112/fraud-detection) (synthetic, CC0-1.0). The review guidelines in `apps/kb/guidelines/` are fictional.

## Start here

| Read | To understand |
|---|---|
| [design/models-and-benchmarks.md](design/models-and-benchmarks.md) | the data, the features, how models are compared, the results, the live hold line and the CI gate |
| [design/fine-tuning.md](design/fine-tuning.md) | how a 0.5B model was taught to flag fraud from text with LoRA, and how it compares with gradient boosting |
| [design/agents.md](design/agents.md) | the review and chat agents (LangGraph), the guidelines search, and the decision cards that keep a person in charge |
| [design/infrastructure.md](design/infrastructure.md) | the container images, Pulumi, LocalStack and OrbStack setup, and the safety guards |
| [k8s/README.md](k8s/README.md) | the Kubernetes manifests, bringing the local fleet up, and the commands to explore it |
| [report.pdf](report.pdf) | the whole project end to end, as one 20-page report |

## How it works

```
Faker stream ──> card history features ──> transaction as text ──> Qwen2.5-0.5B + LoRA adapter
                 (src/utils/features.py)   (src/utils/text.py)      "fraud? yes / no" (src/utils/llm.py)
                                                                          │
                                         below 0.55: approved             │ 0.55 or more: held
                                                                          v
                     LangGraph review: facts in code ─> guideline search ─> block or verify? ─> note by the model
                                                                          │                  ─> decision card
                                                                          v
                     Review screen (websocket): live table + chat with the agent; a person presses the decision
```

## Results at a glance

| Model | Test AUC | Fraud caught | Legit flagged | Per transaction |
|---|---|---|---|---|
| Gradient boosting (baseline) | 0.997 | 97.2% | 2.1% | 0.002 ms |
| SmolLM2-360M + LoRA | 0.971 | 89.4% | 5.6% | 23 ms |
| **Qwen2.5-0.5B + LoRA** (used by the app) | 0.987 | 95.0% | 6.0% | 22 ms |
| Qwen2.5-1.5B + LoRA | 0.986 | 94.2% | 5.8% | 77 ms |

- **The comparison:** a small LLM learns the task from plain text, but gradient boosting is still the better pure scorer. The LLM is used because the same model also writes the review notes and chats.
- **The live hold line is 0.55.** It flags 1.9% of legit transactions and still catches 89.0% of fraud.
- **The review notes need checking:** the 0.5B model's notes sometimes claim things the facts don't support, so the screen shows the facts from code next to every note.

Details: [design/models-and-benchmarks.md](design/models-and-benchmarks.md).

## Quick start

Needs Python 3.12 (pinned in `.python-version`) and [uv](https://docs.astral.sh/uv/).

```bash
make init     # .venv, pinned requirements, the Kaggle dataset into datasets/ (gitignored)
make serve    # http://localhost:8000
```

- **First start:** the app downloads the base model from Hugging Face (about 1 GB), then streams a transaction every 2 seconds.
- **State is in memory,** so a restart starts from an empty screen.
- **Settings go in `.env`** (copy `.env.example`), or you can export them in your shell.

To run it on Kubernetes with AWS services instead, see [k8s/README.md](k8s/README.md):

```bash
make image up     # LocalStack pod -> Pulumi creates S3, DynamoDB, Kinesis -> the app; http://localhost:8080
make k8s-status   # what is running; k8s/README.md lists commands to explore pods, logs, config and LocalStack
make down
```

## Repository map

```
apps/                        the FastAPI app
  main.py                    startup: model files, stored state, stream
  configs.py                 settings (memory / DynamoDB, local / Kinesis stream, local / S3 model)
  core/                      model.py (the loaded model), state.py (memory, websocket clients), store.py (DynamoDB)
  endpoints/v1/transactions/ scoring pipeline, decisions, chat, decision-card answers
  endpoints/v1/agent/        LangGraph graphs, prompts, guideline search, decision cards
  endpoints/v1/stream/       Faker generator, stream loop, Kinesis producer and consumer
  endpoints/v1/live/         the websocket
  kb/guidelines/             six fictional review guidelines
  static/public/             the review screen (Tailwind, IBM Plex, Phosphor icons)
src/utils/                   datacleaner, features, text, llm: shared by notebooks, app and tests
notebooks/                   1 EDA -> 2 features -> 3 fine-tuning -> 4 live tuning
models/best.json             the chosen model, its thresholds and its CI gate
models/adapters/qwen2.5-0.5b the LoRA adapter the app uses (8.3 MB)
evals/golden/                golden dataset: 250 fraud and 250 legit test transactions, split by card
evals/results/               notebook 3 results
infra/                       Pulumi program: the AWS infrastructure (local and aws stacks), and safety guards
k8s/                         plain Kubernetes manifests: local/ (app + LocalStack), aws/ (EKS); README to explore them
scripts/                     package_model.py (bundle image), docker_smoke.sh, render_k8s.py (aws manifests)
e2e/                         browser check with real clicks and typing (make e2e)
tests/                       unit, app (fake model), AWS (moto), infra (Pulumi mocks), golden
design/                      how each part was designed (start here)
Dockerfile, requirements/    the container image; dev.txt and app.txt pins
```

## Development

```bash
make test          # unit, app and infra tests with a coverage gate (88%)
make golden        # the real model on the golden holdout, against the gate in models/best.json
make e2e           # browser check against a running app (URL=..., PATIENCE=... for slower CPU)
make format        # black and ruff --fix
make lint          # black --check and ruff
make image smoke   # build the app image and smoke-test it
make bundle smoke-bundle   # the model packaged as a Docker image, smoke-tested by scoring a transaction
```

**CI/CD** (`.github/workflows/ci.yml`) runs on every push and pull request:

| Job | What it checks |
|---|---|
| Format and lint | black, ruff, and the Dockerfile with hadolint |
| Tests and coverage | unit, app and infra tests; fails below 88% coverage; keeps `coverage.xml` |
| Golden model gate | the committed adapter on CPU must reach the gate in `models/best.json` |
| Docker images | builds the app image and the model bundle (app plus fine-tuned model), and smoke-tests both; the bundle must score a transaction with the real model |

A version tag (`git tag v1.0.0 && git push --tags`) also publishes `fraud-review` and `fraud-review-bundle` to GitHub Container Registry and creates a release with `report.pdf`. Dependabot opens weekly pull requests for pinned packages, actions and the base image.

The model bundle runs anywhere with Docker and no other setup:

```bash
docker run -p 8080:8080 ghcr.io/<owner>/fraud-review-bundle:<version>   # http://localhost:8080
```

## API

| Method | Path | |
|---|---|---|
| GET | `/api/v1/health` | model, hold line, and the store, stream and model sources |
| GET | `/api/v1/transactions?limit=100` | newest first |
| POST | `/api/v1/transactions` | score one transaction by hand |
| GET | `/api/v1/transactions/{id}` | one transaction, with its review and chat |
| POST | `/api/v1/transactions/{id}/decision` | `release`, `request_verification` or `block` |
| POST | `/api/v1/transactions/{id}/chat` | ask the agent about any transaction; may return a decision card |
| POST | `/api/v1/transactions/{id}/chat/{index}/answer` | press an option on the decision card at that chat position (or `dismiss`) |
| GET, POST | `/api/v1/stream`, `/api/v1/stream/start`, `/api/v1/stream/stop` | the Faker stream |
| WS | `/api/v1/ws` | live events: transaction, review, status, chat |

## Data and safety rules

- **Raw data is never committed,** and personal fields (name, street, date of birth, job, card number) never reach a language model. Gender is kept in the data but never written into the model's text.
- **No secrets in git.** `.env` is gitignored; `.env.example` is the template.
- **Infrastructure commands can't reach other clusters or accounts.** Every Kubernetes command names `--context orbstack`, the local stack uses fake AWS keys, and the real-AWS stack refuses to run without a named profile and an explicit confirmation ([design/infrastructure.md](design/infrastructure.md#safety-guards)).

## Status and what's next

- **Done:**
  - the models, the app, the review screen and the agents;
  - the CI gate;
  - the container and Pulumi program, tested with moto and Pulumi's mocks.
- **Pending:**
  - the full run on LocalStack and OrbStack, which needs a LocalStack token;
  - the real-AWS deploy, which needs an account, a budget and an EKS cluster.
- **Designed, not built:** a per-card profile page with a map, distances and the agent chat.

# How the infrastructure was designed

**Goal:** one set of infrastructure code that runs the app on a laptop today and on real AWS later, by switching configuration rather than rewriting.

**Status:**
- **Built and tested:** the app changes, the container image, the Pulumi program for both stacks, the safety guards and the `make` targets. They are tested with moto (fake AWS) and Pulumi's mocks.
- **Not yet run:** the full deployment on LocalStack and OrbStack. It needs a LocalStack auth token.
- **Not deployed on purpose:** the real-AWS stack.

## The short version

```
Your Mac
├── make serve ─────────────── the app in one process, state in memory (default)
└── OrbStack
    ├── LocalStack container :4566 ── S3, DynamoDB, Kinesis (an AWS emulator)
    └── Kubernetes (context "orbstack"), namespace "fraud"
        └── fraud-review pod ── http://localhost:8080
              ├── model files from S3
              ├── transactions, decisions, chats, card history in DynamoDB
              └── the transaction stream through Kinesis
```

One Pulumi program (`infra/`) creates the AWS resources and the Kubernetes objects. Its two stacks:

| Stack | AWS services | Kubernetes | Status |
|---|---|---|---|
| `local` | LocalStack, fake keys | OrbStack, context `orbstack` | ready to run once you have a LocalStack token |
| `aws` | real AWS, your named profile | an existing EKS cluster | written and tested, not deployed |

## Why it looks like this

| Option | Verdict | Reason |
|---|---|---|
| **Kubernetes everywhere, AWS services around it** | **chosen** | The app runs on OrbStack's Kubernetes now and on EKS later, from the same code. S3, DynamoDB and Kinesis come from LocalStack now and from AWS later. |
| ECS Fargate on AWS, plain Docker locally | rejected | LocalStack's free plan has no ECS, so the container half could only be tested on real AWS. |
| AWS services only, the app stays outside | rejected | Nothing would deploy the app, so it only half proves the goal. |

Constraints that shaped it:
- **LocalStack needs a free account and token** (since release 2026.03.0). The free Hobby plan covers S3, DynamoDB and Kinesis, but not ECS, ECR or EKS, which is why compute runs on OrbStack.
- **This Mac's default `kubectl` context is a production cluster,** and its only AWS profile is `default`. Every design choice keeps commands away from both (see [Safety guards](#safety-guards)).
- **Pulumi is logged in to a cloud account on this Mac.** This project's state stays in a local folder instead.
- **No GPU in the pod.** The model runs on CPU there, so scoring and chat are slower than with `make serve` on the Mac's GPU. That's accepted.

## How the app changed

Three settings switch the app from local to AWS services. The defaults keep it exactly as it was, so `make serve` and every older test are unchanged.

| Setting | Default | On Kubernetes | What changes |
|---|---|---|---|
| `STORE` | `memory` | `dynamodb` | Every change is also written to DynamoDB. On startup, memory is refilled from it. |
| `STREAM_SOURCE` | `local` | `kinesis` | The Faker producer puts transactions on Kinesis, and a consumer scores them. |
| `MODEL_SOURCE` | `local` | `s3` | On startup the app downloads the model files from S3 into `/models`. |

### DynamoDB: write-through persistence

Memory stays the working copy the app reads from; DynamoDB is the copy that survives a restart (`apps/core/store.py`).

| Table | Key | Holds |
|---|---|---|
| `fraud-transactions` | `txn_id` | The full record as JSON text, which avoids DynamoDB's Decimal handling. Index `recent` (`feed`, `time`) lists the newest 500 at startup; index `by_card` (`card_id`, `time`) serves per-card lookups. |
| `fraud-history` | `card_id` + `sort` (`time#txn_id`) | Raw transactions, which feed the card-history features. |
| `fraud-meta` | `name` | The Kinesis checkpoint (last sequence number per shard). |

- A failed write is logged and the app carries on from memory, so a stopped LocalStack never stops scoring.
- After a restart, the stream's clock carries on past the newest stored transaction, so new charges are dated after old ones.
- Card profiles (age, town size) come from a fixed seed, so they stay the same across restarts. Transaction ids stay random, so restarts never reuse them.

### Kinesis: the stream

`apps/endpoints/v1/stream/kinesis.py`:
- **Producer:** puts each generated transaction with partition key `card_id`, so each card's charges stay in order.
- **Consumer:** reads from the saved checkpoint, scores each new transaction, and saves the checkpoint after every record.
- **Delivered twice:** skipped, because Kinesis delivers at least once and a known `txn_id` is not scored again.
- **A record that can't be read or scored:** logged and passed over, so one bad record never blocks the stream.
- **Pause stream:** stops the producer only. The consumer catches up, then waits.

### S3: the model files

The bucket mirrors what the app loads:

```
best.json                              chosen model, thresholds, CI gate
adapter/adapter_config.json            the LoRA adapter (8.3 MB)
adapter/adapter_model.safetensors
base/config.json, base/model.safetensors, base/tokenizer*.json, ...   Qwen2.5-0.5B-Instruct (~950 MB)
```

On startup the app downloads each file once. If a required file is missing, for example while the upload is still running, the app stops with a message naming the file, rather than passing its health check with half a model.

### Startup order

1. With `MODEL_SOURCE=s3`, download the model files. A missing bucket or file stops the app with its name.
2. With `STORE=dynamodb`, check the three tables exist (a missing one stops the app with its name), then reload memory.
3. Move the stream's clock past the stored data.
4. Start the Kinesis consumer, then the producer.

## The container images

One `Dockerfile` builds two images:

| Target | Image | Model | Use |
|---|---|---|---|
| `app` | `fraud-review` (about 2 GB) | none; downloaded from S3 at startup (`MODEL_SOURCE=s3`) | Kubernetes, with the model files in S3 |
| `bundle` | `fraud-review-bundle` (about 3.9 GB) | baked into `/models` (`MODEL_SOURCE=dir`) | anywhere with Docker: `docker run -p 8080:8080 ...` |

`scripts/package_model.py` lays out the bundle's model folder: `best.json`, the adapter, and the base model copied from the Hugging Face cache (symlinks followed). The bundle sets `HF_HUB_OFFLINE=1`, so it never contacts Hugging Face at runtime, and it refuses to start if a model file is missing. `scripts/docker_smoke.sh` starts an image and checks it answers; for the bundle it also scores a transaction with the real model. CI runs both smoke tests on every push.

The `app` target:
- `python:3.12-slim`, built for ARM64, which matches Apple Silicon now and Graviton nodes later.
- CPU-only torch 2.16.0 from the PyTorch CPU index, then the runtime packages in `requirements/app.txt`. A test checks they use the same pins as `requirements/dev.txt`.
- No Jupyter, Pulumi or test tools. No data, notebooks or models (`.dockerignore`); the model comes from S3.
- Runs as a non-root user (uid 10001) on port 8080. About 2 GB.
- Built on OrbStack's Docker (`make image`). OrbStack's Kubernetes uses local images directly, so the `local` stack needs no registry.

## The Pulumi program

Files in `infra/`:

| File | Role |
|---|---|
| `Pulumi.yaml` | Project. State backend `file://./.pulumi-state` (gitignored), never Pulumi Cloud. |
| `Pulumi.local.yaml` / `Pulumi.aws.yaml` | Stack settings. Committed, with no secrets. |
| `fraud_stack.py` | Every resource, in plain functions shared by both stacks. |
| `__main__.py` | Reads the stack's settings and calls `build`. |
| `guards.py` | The safety checks, run by the Makefile and by the `aws` stack itself. |

What `build` creates:

1. **An AWS provider.**
   - `local`: keys `test`/`test`, LocalStack endpoints for S3, DynamoDB, Kinesis, IAM and STS, and every "skip" option, so it can't reach a real account.
   - `aws`: region plus your named profile, nothing else.
2. **The model bucket** and one upload per file. On `aws`, AWS adds a unique suffix to the name, because S3 names are global.
3. **The three DynamoDB tables** (pay per request) and **the Kinesis stream** (one shard).
4. **A Kubernetes provider.**
   - `local`: context `orbstack`, written into the code.
   - `aws`: your EKS cluster's own kubeconfig and context.
5. **Kubernetes objects:**
   - namespace `fraud`;
   - a ConfigMap with the app settings, including the LocalStack address on `local`;
   - on `local`, a Secret with the fake keys;
   - a Deployment: one replica, probes on `/api/v1/health`, and an emptyDir for `/models`. It waits for the model uploads, tables, stream, config and keys before starting.
   - a LoadBalancer Service on port 8080.
6. **`aws` only:**
   - an ECR repository;
   - an IAM policy limited to the bucket, tables and stream;
   - a role the pod assumes through the cluster's OIDC provider;
   - a monthly budget alarm. Your handoff notes require one before the first deploy.
   - The Service is internal: the app has no login, so it is reachable only inside the VPC. It also sets a load balancer class, so without AWS's load balancer controller nothing is created rather than a public load balancer.

Pods reach LocalStack at `http://host.docker.internal:4566`; Pulumi on the Mac uses `http://localhost:4566`. Both come from stack settings.

Values that are machine-specific or personal never go into committed stack files. They come from environment variables:
- `FRAUD_IMAGE` and `FRAUD_BASE_MODEL_DIR` (set by `make infra-up`);
- `FRAUD_KUBECONFIG` and `FRAUD_BUDGET_EMAIL` (real AWS only).

## Safety guards

| Risk | Guard |
|---|---|
| A command reaches the production cluster that is this Mac's default context | Every `kubectl` call names `--context orbstack`. The local Kubernetes provider has `context="orbstack"` in code. `guards.py` refuses when that context doesn't exist. |
| Something falls back to a default cluster or AWS profile | Pulumi's default providers are turned off in both stack files; every resource names its provider. |
| The local stack touches a real AWS account | Fake keys, LocalStack endpoints, and no profile read. |
| The `aws` stack runs by accident or with the wrong account | It needs `AWS_PROFILE` set and not `default`, no access-key variables (SDKs would prefer them over the profile), its own kubeconfig rather than `~/.kube/config`, and `CONFIRM_REAL_AWS=yes`. The stack runs this check itself, so a direct `pulumi up` can't skip it. |
| Infrastructure state leaves the laptop | File backend in `Pulumi.yaml`, also pinned by the Makefile through `PULUMI_BACKEND_URL`. |
| The LocalStack token leaks | It lives in `.env` (gitignored, owner-only) or your shell. It's never in the repo, the image or the stack settings. `.env.example` is the committed template, with no values. |
| LocalStack wiped while Pulumi thinks everything exists | `make infra-up` runs `pulumi refresh` before `pulumi up`, and the app names any missing bucket, table or model file at startup. |

## Running it

You need:
- a free LocalStack account, with its token in `.env` as `LOCALSTACK_AUTH_TOKEN`;
- OrbStack's Kubernetes turned on (`orb config set k8s.enable true`);
- the base model in the Hugging Face cache (run `make serve` once).

```bash
make localstack-up      # start LocalStack (refuses without the token)
make image              # build fraud-review:<git sha> on OrbStack's Docker
make infra-up           # pulumi refresh + up on the local stack
make k8s-status         # kubectl --context orbstack -n fraud get pods,svc
make e2e URL=http://localhost:8080 PATIENCE=300   # browser check against the pod
make infra-down localstack-down
```

What survives what:

| Event | Data |
|---|---|
| App or pod restart | Kept: it's in DynamoDB. |
| LocalStack restart or reboot | Lost. The free plan keeps no state, so `make infra-up` recreates everything, including re-uploading the ~950 MB model. |

## How it's tested

| What | How | Where |
|---|---|---|
| DynamoDB write-through, restart reload, failed writes, startup checks | moto | `tests/apps/test_store.py` |
| Kinesis ordering per card, checkpoint resume, records delivered twice, bad records | moto | `tests/apps/test_kinesis.py` |
| Model download from S3, missing bucket or file | moto | `tests/apps/test_model_source.py` |
| Both Pulumi stacks: providers, resources, table keys, pod settings, dependencies, internal Service | Pulumi mocks, no cloud | `tests/infra/test_stacks.py` |
| Guards: contexts, profiles, access keys, kubeconfig, token | unit tests | `tests/infra/test_guards.py` |
| Image and requirements, `.env` handling, Makefile guards | file checks | `tests/test_packaging.py` |
| The whole UI with real clicks and typing | headless Chrome | `e2e/browser_check.py` (`make e2e`) |

The real deployment on LocalStack and OrbStack is a separate scripted run, with these checks:
- the pod is ready and health reports `dynamodb`, `kinesis` and `s3`;
- the browser check passes against :8080;
- the data survives deleting the pod;
- S3, DynamoDB and Kinesis have the expected contents.

## Known limits and next steps

- **The end-to-end run on LocalStack and OrbStack is pending.** It needs your LocalStack token and Kubernetes turned on.
- **One replica.** The websocket broadcast is in-process, so more replicas would need a shared message channel.
- **The `aws` stack needs an existing EKS cluster.** Creating one with `pulumi-eks` is a follow-up.
- **Smaller deferred items:**
  - a startup check for the Kinesis stream;
  - backoff and longer-lived shard iterators in the consumer;
  - a `Recreate` update strategy, so two consumers never overlap;
  - image tags that change with uncommitted edits;
  - binding LocalStack to localhost only.

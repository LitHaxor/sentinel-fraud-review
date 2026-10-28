# How the infrastructure was designed

**Goal:** one set of infrastructure code that runs the app on a laptop today and on real AWS later, by switching configuration rather than rewriting.

**Status:**
- **Built and tested:** the app changes, the container images, the Pulumi program for both stacks, the Kubernetes manifests, the safety guards and the `make` targets. They are tested with moto (fake AWS), Pulumi's mocks, checks on the manifest YAML, and `kubeconform` schema validation.
- **Not yet run:** the full deployment on LocalStack and OrbStack. It needs a LocalStack auth token.
- **Not deployed on purpose:** the real-AWS stack.

## The short version

```
Your Mac
├── make serve ─────────────── the app in one process, state in memory (default)
└── OrbStack Kubernetes (context "orbstack")
    ├── namespace localstack: LocalStack pod :4566 ── S3, DynamoDB, Kinesis (an AWS emulator)
    └── namespace fraud: fraud-review pod ── http://localhost:8080
          ├── model files from S3
          ├── transactions, decisions, chats, card history in DynamoDB
          └── the transaction stream through Kinesis
```

Two tools, one job each:
- **Pulumi** (`infra/`) creates the infrastructure: the bucket and model upload, the tables and the stream. On AWS it also creates the image registry, the pod's IAM role and a budget alarm.
- **Plain Kubernetes manifests** (`k8s/`) run LocalStack and the app. [k8s/README.md](../k8s/README.md) lists every file and the commands to explore the running cluster.

| Target | Infrastructure (Pulumi stack) | App (manifests) | Status |
|---|---|---|---|
| local | `local`: LocalStack, fake keys | `k8s/local/` on OrbStack | ready to run once you have a LocalStack token |
| AWS | `aws`: real AWS, your named profile | `k8s/aws/` on an existing EKS cluster | written and tested, not deployed |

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
| `fraud_stack.py` | Every AWS resource, in plain functions shared by both stacks. No Kubernetes objects. |
| `__main__.py` | Reads the stack's settings and calls `build`. |
| `guards.py` | The safety checks, run by the Makefile and by the `aws` stack itself. |

What `build` creates:

1. **An AWS provider.**
   - `local`: keys `test`/`test`, LocalStack endpoints for S3, DynamoDB, Kinesis, IAM and STS, and every "skip" option, so it can't reach a real account.
   - `aws`: region plus your named profile, nothing else.
2. **The model bucket** and one upload per file. On `aws`, AWS adds a unique suffix to the name, because S3 names are global.
3. **The three DynamoDB tables** (pay per request) and **the Kinesis stream** (one shard).
4. **`aws` only:**
   - an ECR repository;
   - an IAM policy limited to the bucket, tables and stream;
   - a role that the app's service account (`fraud/fraud-review`) assumes through the cluster's OIDC provider;
   - a monthly budget alarm. Your handoff notes require one before the first deploy.

Its outputs are what the manifests need:
- both stacks export `bucket`, `tables` and `stream`;
- `aws` also exports `role_arn` and `repository_url`, which `make aws-manifests` writes into `k8s/aws/`.

Pulumi on the Mac reaches LocalStack at `http://localhost:4566`, where OrbStack serves LocalStack's LoadBalancer service. The app inside the cluster reaches it at `http://localstack.localstack.svc.cluster.local:4566`.

Values that are machine-specific or personal never go into committed stack files. They come from environment variables:
- `FRAUD_BASE_MODEL_DIR` (set by `make infra-up`);
- `FRAUD_BUDGET_EMAIL` (real AWS only).

## The Kubernetes manifests

Plain YAML in `k8s/`, applied with `kubectl --context orbstack apply -f`. One file per object, numbered in apply order. [k8s/README.md](../k8s/README.md) has the full list and the commands to explore them.

| Object | Key settings |
|---|---|
| Namespace `fraud` | Pod Security `restricted`: non-root, no privilege escalation, no capabilities. |
| ServiceAccount `fraud-review` | No API token mounted locally. On AWS it carries the IAM role ARN, so the pod gets AWS access without keys. |
| ConfigMap `fraud-review-config` | `STORE=dynamodb`, `STREAM_SOURCE=kinesis`, `MODEL_SOURCE=s3`, and the table, stream and bucket names Pulumi creates. A test checks they match. |
| Secret `fraud-review-aws` | Local only: LocalStack's fake keys. |
| Deployment `fraud-review` | One replica. `Recreate` updates, so two stream consumers never overlap. A startup probe allows 15 minutes for the model download; then readiness and liveness probes, CPU and memory requests and limits, and the restricted security context. |
| Service `fraud-review` | LoadBalancer on 8080, `http://localhost:8080` on OrbStack. On AWS it is internal, and its load balancer class fails closed. |
| HorizontalPodAutoscaler | On CPU, capped at one replica: the stream consumer and the websocket broadcast run inside the pod, so a second replica would score every transaction twice. |
| LocalStack (`k8s/local/localstack/`) | Its own namespace, pinned image, token from the Secret `localstack-auth` (created from `.env` by `make localstack-up`, never written into a file). |

The local and AWS Deployments are kept identical apart from the image and the keys, and a test fails if they drift apart. On AWS, `scripts/render_k8s.py` fills the `${IMAGE}`, `${ROLE_ARN}`, `${MODEL_BUCKET}` and `${AWS_REGION}` placeholders from Pulumi's outputs into `build/k8s/aws/` (gitignored), so account-specific values never enter git.

## Safety guards

| Risk | Guard |
|---|---|
| A command reaches the production cluster that is this Mac's default context | Every `kubectl` call names `--context orbstack`, and `guards.py` refuses when that context doesn't exist. Pulumi has no Kubernetes provider at all. |
| Something falls back to a default cluster or AWS profile | Pulumi's default providers are turned off in both stack files; every resource names its provider. |
| The local stack touches a real AWS account | Fake keys, LocalStack endpoints, and no profile read. |
| The `aws` stack runs by accident or with the wrong account | It needs `AWS_PROFILE` set and not `default`, no access-key variables (SDKs would prefer them over the profile), and `CONFIRM_REAL_AWS=yes`. The stack runs this check itself, so a direct `pulumi up` can't skip it. |
| The AWS manifests go to the wrong cluster | `make aws-app-up` also needs the EKS cluster's own kubeconfig (`FRAUD_KUBECONFIG`), and refuses `~/.kube/config`. |
| Infrastructure state leaves the laptop | File backend in `Pulumi.yaml`, also pinned by the Makefile through `PULUMI_BACKEND_URL`. |
| The LocalStack token leaks | It lives in `.env` (gitignored, owner-only) or your shell, and becomes the Kubernetes Secret `localstack-auth`. It's never in the repo, a manifest, the image or the stack settings. `.env.example` is the committed template, with no values. |
| LocalStack wiped while Pulumi thinks everything exists | `make infra-up` runs `pulumi refresh` before `pulumi up`, and the app names any missing bucket, table or model file at startup. |

## Running it

You need:
- a free LocalStack account, with its token in `.env` as `LOCALSTACK_AUTH_TOKEN`;
- OrbStack's Kubernetes turned on (`orb config set k8s.enable true`);
- the base model in the Hugging Face cache (run `make serve` once).

```bash
make image              # build fraud-review:local on OrbStack's Docker
make up                 # LocalStack pod, then Pulumi (refresh + up), then the app manifests
make k8s-status         # pods and services in both namespaces
make e2e URL=http://localhost:8080 PATIENCE=300   # browser check against the pod
make down               # app, infrastructure, LocalStack
```

To look around the running cluster (pods, logs, config, networking, the autoscaler, and what is inside LocalStack), use the commands in [k8s/README.md](../k8s/README.md#explore-it).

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
| Both Pulumi stacks: providers, resources, table keys, IAM trust and policy, exports, no Kubernetes objects | Pulumi mocks, no cloud | `tests/infra/test_stacks.py` |
| The manifests: objects, namespaces, probes, resources, security context, config matching Pulumi's names, no secret values, local and AWS kept in step | YAML checks | `tests/test_k8s_manifests.py` |
| Filling the AWS manifests from Pulumi's outputs | unit tests | `tests/test_render_k8s.py` |
| Every manifest against the Kubernetes 1.31 schemas | `kubeconform -strict` (CI) | `.github/workflows/ci.yml` |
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
- **One replica.** The stream consumer and the websocket broadcast run in the pod, so the HPA is capped at one. Raising it needs the consumer as its own single-replica Deployment and a shared channel for live events.
- **The `aws` stack needs an existing EKS cluster.** Creating one with `pulumi-eks` is a follow-up.
- **Smaller deferred items:**
  - a startup check for the Kinesis stream;
  - backoff and longer-lived shard iterators in the consumer;
  - image tags that change with uncommitted edits;
  - pushing the app image to ECR as part of `make aws-app-up`;
  - NetworkPolicies limiting which pods may reach LocalStack and the app.

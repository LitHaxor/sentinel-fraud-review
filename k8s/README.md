# Kubernetes manifests

Plain Kubernetes YAML, applied with `kubectl apply -f`. Pulumi (`infra/`) sets up the infrastructure: S3 and the model upload, DynamoDB and Kinesis. These manifests run LocalStack and the app.

```
k8s/
├── local/                     the app on OrbStack (namespace fraud)
│   ├── 00-namespace.yaml        namespace, Pod Security "restricted"
│   ├── 10-serviceaccount.yaml   the app's identity (no API token mounted)
│   ├── 20-configmap.yaml        settings: DynamoDB, Kinesis, S3 via LocalStack in the cluster
│   ├── 21-secret.yaml           LocalStack's fake keys (test/test), not real credentials
│   ├── 30-deployment.yaml       the app: probes, resources, security context, /models volume
│   ├── 40-service.yaml          LoadBalancer on :8080 -> http://localhost:8080
│   ├── 50-hpa.yaml              autoscaler on CPU, capped at 1 replica (see the file)
│   └── localstack/            the AWS emulator (namespace localstack)
│       ├── 00-namespace.yaml
│       ├── 10-deployment.yaml   token from the Secret localstack-auth, never from a file
│       └── 20-service.yaml      :4566 inside the cluster and on localhost
└── aws/                       the app on EKS: the same objects, an IAM role instead of keys,
                               an internal load balancer, ${...} filled from Pulumi outputs
```

**Always name the context.** This Mac's default `kubectl` context is a production cluster, so every command below passes `--context orbstack`. To save typing, define an alias in your shell:

```bash
alias k='kubectl --context orbstack'
k config current-context   # still shows your default; the alias pins orbstack per command
```

## Bring the local fleet up

```bash
make image        # build fraud-review:local
make up           # 1. LocalStack pod   2. Pulumi creates S3, DynamoDB, Kinesis in it   3. the app
make k8s-status   # pods and services in both namespaces
make down         # the reverse: app, infrastructure, LocalStack
```

`make up` runs the same steps you can run by hand:

```bash
k apply -f k8s/local/localstack/00-namespace.yaml
k -n localstack create secret generic localstack-auth --from-literal=LOCALSTACK_AUTH_TOKEN="$LOCALSTACK_AUTH_TOKEN"
k apply -f k8s/local/localstack/
make infra-up                      # Pulumi, against http://localhost:4566
k apply -f k8s/local/
k -n fraud rollout status deploy/fraud-review
```

The app is at http://localhost:8080 once its pod is ready. The first start downloads the model from S3, so allow a few minutes.

## Explore it

### What is running

| Command | Shows |
|---|---|
| `k get pods -A` | every pod in every namespace |
| `k -n fraud get all` | the app's pod, deployment, replica set, service and autoscaler |
| `k -n localstack get all` | LocalStack's pod and service |
| `k -n fraud get pods -o wide` | which node each pod is on, and its IP |
| `k -n fraud get deploy fraud-review -o yaml` | the deployment as the cluster sees it, with status |

### Logs and events

| Command | Shows |
|---|---|
| `k -n fraud logs deploy/fraud-review -f` | the app's log, live (model download, scoring, errors) |
| `k -n fraud logs deploy/fraud-review --previous` | the log of the last crashed container |
| `k -n localstack logs deploy/localstack -f` | every AWS call LocalStack receives |
| `k -n fraud get events --sort-by=.lastTimestamp` | scheduling, image, probe and restart events, newest last |
| `k -n fraud describe pod -l app.kubernetes.io/name=fraud-review` | probe results, restarts and the reason for the last one |

### Inside the app's pod

| Command | Shows |
|---|---|
| `k -n fraud exec deploy/fraud-review -- env \| sort` | the settings the app actually got |
| `k -n fraud exec deploy/fraud-review -- ls -R /models` | the model files downloaded from S3 |
| `k -n fraud exec deploy/fraud-review -- id` | the user it runs as (uid 10001, not root) |
| `k -n fraud exec -it deploy/fraud-review -- sh` | a shell in the container |

### Config and secrets

| Command | Shows |
|---|---|
| `k -n fraud get configmap fraud-review-config -o yaml` | the app's settings |
| `k -n fraud get secret fraud-review-aws -o jsonpath='{.data}'` | LocalStack's fake keys, base64 (`test`/`test`) |
| `k -n localstack get secret localstack-auth -o go-template='{{range $k, $v := .data}}{{$k}}{{"\n"}}{{end}}'` | the key names only, so the token is never printed |

### Networking

| Command | Shows |
|---|---|
| `k get svc -A` | services and their ports; OrbStack serves LoadBalancer services on localhost |
| `curl -s localhost:8080/api/v1/health` | the app from your Mac: model, hold line, `dynamodb`, `kinesis`, `s3` |
| `curl -s localhost:4566/_localstack/health` | LocalStack from your Mac, service by service |
| `k -n fraud port-forward svc/fraud-review 8081:8080` | another way in, if localhost:8080 is taken |
| `k -n fraud exec deploy/fraud-review -- python -c "import urllib.request; print(urllib.request.urlopen('http://localstack.localstack.svc.cluster.local:4566/_localstack/health').read())"` | the app reaching LocalStack by its in-cluster name |

### Scaling and rollouts

| Command | Shows or does |
|---|---|
| `k -n fraud get hpa` | the autoscaler: CPU now against the 80% target, replicas (capped at 1) |
| `k -n fraud describe hpa fraud-review` | why it did or did not scale |
| `k -n fraud top pods` | CPU and memory per pod (needs metrics-server) |
| `make image && k -n fraud rollout restart deploy/fraud-review` | runs a fresh build of the app |
| `k -n fraud rollout status deploy/fraud-review` | waits until the new pod is ready |
| `k -n fraud rollout history deploy/fraud-review` / `rollout undo ...` | earlier versions, and going back to one |

### The AWS side, inside LocalStack

LocalStack takes LocalStack's fake keys, never a real profile:

```bash
awslocal() { AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test aws --endpoint-url http://localhost:4566 --region us-east-1 "$@"; }
```

| Command | Shows |
|---|---|
| `awslocal s3 ls s3://fraud-models-local --recursive --human-readable` | the model files Pulumi uploaded |
| `awslocal dynamodb list-tables` | `fraud-transactions`, `fraud-history`, `fraud-meta` |
| `awslocal dynamodb scan --table-name fraud-transactions --select COUNT` | how many transactions are stored |
| `awslocal dynamodb get-item --table-name fraud-meta --key '{"name": {"S": "kinesis:shardId-000000000000"}}'` | where the stream consumer is up to |
| `awslocal kinesis describe-stream-summary --stream-name fraud-transactions` | the stream and its shard count |

### The infrastructure, from Pulumi's side

```bash
cd infra
export PULUMI_BACKEND_URL=file://./.pulumi-state PULUMI_CONFIG_PASSPHRASE=
pulumi stack output --stack local      # bucket, tables, stream
pulumi stack --stack local             # every resource Pulumi manages
```

## When something is wrong

| You see | Likely cause | Do this |
|---|---|---|
| `refusing: no kube context named orbstack` | OrbStack's Kubernetes is off | `orb config set k8s.enable true` |
| LocalStack pod `CreateContainerConfigError` | the Secret `localstack-auth` is missing | put the token in `.env`, then `make localstack-up` |
| App pod `ErrImageNeverPull` or `ImagePullBackOff` | no local image `fraud-review:local` | `make image` |
| App pod `CrashLoopBackOff`, log says `missing DynamoDB table` or `missing S3 bucket` | the infrastructure is not there (for example after a LocalStack restart) | `make infra-up`, then `k -n fraud rollout restart deploy/fraud-review` |
| App pod stays `0/1` for minutes | still downloading the model from S3 | watch `k -n fraud logs deploy/fraud-review -f` |
| HPA shows `<unknown>` CPU | metrics-server is not installed | install it, or ignore: the HPA is capped at 1 replica |
| Nothing on localhost:8080 | the service has no ready pod yet | `k -n fraud get pods`, then the rows above |

## On AWS

`k8s/aws/` is the same app with three differences:
- the image comes from ECR;
- the pod gets an IAM role through its service account, instead of keys;
- the load balancer is internal.

The `${...}` values come from Pulumi's outputs:

```bash
make aws-manifests     # pulumi stack output (aws) -> build/k8s/aws/, filled in, gitignored
make aws-app-up        # applies them with KUBECONFIG=$FRAUD_KUBECONFIG, never ~/.kube/config
```

Both refuse without a named AWS profile (not `default`), `CONFIRM_REAL_AWS=yes`, and the cluster's own kubeconfig. To explore the EKS cluster, run the same commands as above with `kubectl --kubeconfig "$FRAUD_KUBECONFIG"` in place of the alias.

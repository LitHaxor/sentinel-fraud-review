"""Everything the fraud review app needs, for either stack.

local: AWS services in LocalStack, the app on OrbStack's Kubernetes (context "orbstack").
aws:   the same services on real AWS, the app on an existing EKS cluster.

Only the providers and a few aws-only extras differ; every resource below is shared.
"""

import json
from pathlib import Path

import guards
import pulumi
import pulumi_aws as aws
import pulumi_kubernetes as k8s

NAMESPACE = "fraud"
APP = "fraud-review"
PORT = 8080
TABLE_TRANSACTIONS = "fraud-transactions"
TABLE_HISTORY = "fraud-history"
TABLE_META = "fraud-meta"
STREAM = "fraud-transactions"

KEYS = [
    "target",
    "region",
    "image",
    "localstackUrl",
    "podLocalstackUrl",
    "adapterDir",
    "baseModelDir",
    "bestJson",
    "kubeconfigPath",
    "kubeContext",
    "budgetUsd",
    "budgetEmail",
    "oidcProviderArn",
    "oidcProviderUrl",
]

# Machine-specific or personal values come from the environment, so they never land in
# the committed stack files.
FROM_ENVIRONMENT = {
    "image": "FRAUD_IMAGE",
    "baseModelDir": "FRAUD_BASE_MODEL_DIR",
    "kubeconfigPath": "FRAUD_KUBECONFIG",
    "budgetEmail": "FRAUD_BUDGET_EMAIL",
}

REQUIRED = {
    "local": [
        "region",
        "image",
        "localstackUrl",
        "podLocalstackUrl",
        "adapterDir",
        "baseModelDir",
        "bestJson",
    ],
    "aws": [
        "region",
        "image",
        "kubeconfigPath",
        "kubeContext",
        "awsProfile",
        "budgetUsd",
        "budgetEmail",
        "oidcProviderArn",
        "oidcProviderUrl",
        "adapterDir",
        "baseModelDir",
        "bestJson",
    ],
}


def settings(get, environ):
    """The stack's settings: stack config first, then the environment for personal values.

    The aws stack runs the same guards as the Makefile here, so a direct `pulumi up` cannot
    skip them.
    """
    cfg = {}
    for key in KEYS:
        cfg[key] = get(key)
    for key, variable in FROM_ENVIRONMENT.items():
        if environ.get(variable):
            cfg[key] = environ[variable]
    if cfg.get("target") == "aws":
        guards.check_aws(environ)
        cfg["awsProfile"] = environ["AWS_PROFILE"]
    return cfg


def check_config(cfg):
    target = cfg.get("target")
    if target not in REQUIRED:
        raise ValueError(f"fraud:target must be local or aws, not {target!r}")
    for key in REQUIRED[target]:
        if not cfg.get(key):
            raise ValueError(f"missing setting fraud:{key} for the {target} stack")


def aws_provider(cfg):
    if cfg["target"] == "local":
        url = cfg["localstackUrl"]
        # Fake keys and LocalStack endpoints: this provider can never reach a real account.
        return aws.Provider(
            "aws-localstack",
            region=cfg["region"],
            access_key="test",
            secret_key="test",
            skip_credentials_validation=True,
            skip_requesting_account_id=True,
            skip_metadata_api_check=True,
            s3_use_path_style=True,
            endpoints=[
                aws.ProviderEndpointArgs(s3=url, dynamodb=url, kinesis=url, iam=url, sts=url)
            ],
        )
    # Real AWS: only the named profile, which the guards have checked (never "default").
    return aws.Provider("aws-real", region=cfg["region"], profile=cfg["awsProfile"])


def model_bucket(provider, cfg):
    options = pulumi.ResourceOptions(provider=provider)
    if cfg["target"] == "local":
        bucket = aws.s3.Bucket(
            "models", bucket="fraud-models-local", force_destroy=True, opts=options
        )
    else:
        # Bucket names are global on real AWS, so let AWS add a unique suffix.
        bucket = aws.s3.Bucket("models", bucket_prefix="fraud-models-", opts=options)

    # The layout the app reads (apps/core/model.py): best.json, adapter/<file>, base/<file>.
    files = [("best.json", Path(cfg["bestJson"]))]
    for folder_key, folder in [("adapter", cfg["adapterDir"]), ("base", cfg["baseModelDir"])]:
        for path in sorted(Path(folder).iterdir()):
            if path.is_file():
                files.append((f"{folder_key}/{path.name}", path))
    uploads = []
    for key, path in files:
        upload = aws.s3.BucketObjectv2(
            f"model-{key.replace('/', '-')}",
            bucket=bucket.bucket,
            key=key,
            source=pulumi.FileAsset(str(path)),
            opts=options,
        )
        uploads.append(upload)
    return bucket, uploads


def index(name, hash_key, range_key):
    return aws.dynamodb.TableGlobalSecondaryIndexArgs(
        name=name,
        projection_type="ALL",
        key_schemas=[
            aws.dynamodb.TableGlobalSecondaryIndexKeySchemaArgs(
                attribute_name=hash_key, key_type="HASH"
            ),
            aws.dynamodb.TableGlobalSecondaryIndexKeySchemaArgs(
                attribute_name=range_key, key_type="RANGE"
            ),
        ],
    )


def tables(provider):
    options = pulumi.ResourceOptions(provider=provider)
    transactions = aws.dynamodb.Table(
        "transactions",
        name=TABLE_TRANSACTIONS,
        billing_mode="PAY_PER_REQUEST",
        hash_key="txn_id",
        attributes=[
            aws.dynamodb.TableAttributeArgs(name="txn_id", type="S"),
            aws.dynamodb.TableAttributeArgs(name="feed", type="S"),
            aws.dynamodb.TableAttributeArgs(name="card_id", type="S"),
            aws.dynamodb.TableAttributeArgs(name="time", type="S"),
        ],
        global_secondary_indexes=[
            index("recent", "feed", "time"),
            index("by_card", "card_id", "time"),
        ],
        opts=options,
    )
    history = aws.dynamodb.Table(
        "history",
        name=TABLE_HISTORY,
        billing_mode="PAY_PER_REQUEST",
        hash_key="card_id",
        range_key="sort",
        attributes=[
            aws.dynamodb.TableAttributeArgs(name="card_id", type="S"),
            aws.dynamodb.TableAttributeArgs(name="sort", type="S"),
        ],
        opts=options,
    )
    meta = aws.dynamodb.Table(
        "meta",
        name=TABLE_META,
        billing_mode="PAY_PER_REQUEST",
        hash_key="name",
        attributes=[aws.dynamodb.TableAttributeArgs(name="name", type="S")],
        opts=options,
    )
    return {"transactions": transactions, "history": history, "meta": meta}


def stream(provider):
    return aws.kinesis.Stream(
        "stream",
        name=STREAM,
        shard_count=1,
        opts=pulumi.ResourceOptions(provider=provider),
    )


def k8s_provider(cfg):
    if cfg["target"] == "local":
        # Pinned: this provider only ever talks to OrbStack's cluster.
        return k8s.Provider("k8s-orbstack", context="orbstack")
    return k8s.Provider("k8s-eks", kubeconfig=cfg["kubeconfigPath"], context=cfg["kubeContext"])


def aws_extras(provider, cfg, bucket, tables_by_name, kinesis_stream):
    """Real AWS only: image registry, least-privilege role for the pod, and a budget alarm."""
    options = pulumi.ResourceOptions(provider=provider)
    aws.ecr.Repository("images", name=APP, opts=options)

    table_arns = []
    for table in tables_by_name.values():
        table_arns.append(table.arn)
    policy_document = pulumi.Output.all(bucket.arn, kinesis_stream.arn, *table_arns).apply(
        lambda arns: json.dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": ["s3:GetObject", "s3:ListBucket"],
                        "Resource": [arns[0], f"{arns[0]}/*"],
                    },
                    {
                        "Effect": "Allow",
                        "Action": [
                            "kinesis:PutRecord",
                            "kinesis:GetRecords",
                            "kinesis:GetShardIterator",
                            "kinesis:ListShards",
                            "kinesis:DescribeStreamSummary",
                        ],
                        "Resource": [arns[1]],
                    },
                    {
                        "Effect": "Allow",
                        "Action": [
                            "dynamodb:PutItem",
                            "dynamodb:GetItem",
                            "dynamodb:Query",
                            "dynamodb:Scan",
                            "dynamodb:DescribeTable",
                        ],
                        "Resource": arns[2:] + [f"{arn}/index/*" for arn in arns[2:]],
                    },
                ],
            }
        )
    )
    policy = aws.iam.Policy("app-policy", policy=policy_document, opts=options)

    trust = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Federated": cfg["oidcProviderArn"]},
                    "Action": "sts:AssumeRoleWithWebIdentity",
                    "Condition": {
                        "StringEquals": {
                            f"{cfg['oidcProviderUrl']}:sub": f"system:serviceaccount:{NAMESPACE}:{APP}"
                        }
                    },
                }
            ],
        }
    )
    role = aws.iam.Role("app-role", assume_role_policy=trust, opts=options)
    aws.iam.RolePolicyAttachment(
        "app-role-policy", role=role.name, policy_arn=policy.arn, opts=options
    )

    aws.budgets.Budget(
        "monthly-budget",
        budget_type="COST",
        limit_amount=cfg["budgetUsd"],
        limit_unit="USD",
        time_unit="MONTHLY",
        notifications=[
            aws.budgets.BudgetNotificationArgs(
                comparison_operator="GREATER_THAN",
                threshold=80,
                threshold_type="PERCENTAGE",
                notification_type="ACTUAL",
                subscriber_email_addresses=[cfg["budgetEmail"]],
            )
        ],
        opts=options,
    )
    return role


def app(provider, cfg, bucket, wait_for, role=None):
    """wait_for: resources the pod needs in place before it starts (model files, tables, stream)."""
    options = pulumi.ResourceOptions(provider=provider)
    local = cfg["target"] == "local"
    namespace = k8s.core.v1.Namespace("namespace", metadata={"name": NAMESPACE}, opts=options)
    in_namespace = pulumi.ResourceOptions(provider=provider, depends_on=[namespace])

    settings = {
        "STORE": "dynamodb",
        "STREAM_SOURCE": "kinesis",
        "MODEL_SOURCE": "s3",
        "AWS_REGION": cfg["region"],
        "TABLE_TRANSACTIONS": TABLE_TRANSACTIONS,
        "TABLE_HISTORY": TABLE_HISTORY,
        "TABLE_META": TABLE_META,
        "STREAM_NAME": STREAM,
        "MODEL_BUCKET": bucket.bucket,
        "MODEL_CACHE_DIR": "/models",
    }
    if local:
        settings["AWS_ENDPOINT_URL"] = cfg["podLocalstackUrl"]
    config_map = k8s.core.v1.ConfigMap(
        "config",
        metadata={"name": f"{APP}-config", "namespace": NAMESPACE},
        data=settings,
        opts=in_namespace,
    )

    env_from = [{"configMapRef": {"name": f"{APP}-config"}}]
    needed = [namespace, config_map] + wait_for
    if local:
        # LocalStack's fake keys. On real AWS the pod gets a role instead (see aws_extras).
        keys = k8s.core.v1.Secret(
            "aws-keys",
            metadata={"name": f"{APP}-aws", "namespace": NAMESPACE},
            string_data={"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"},
            opts=in_namespace,
        )
        env_from.append({"secretRef": {"name": f"{APP}-aws"}})
        needed.append(keys)

    pod_spec = {
        "containers": [
            {
                "name": APP,
                "image": cfg["image"],
                "imagePullPolicy": "IfNotPresent",
                "ports": [{"containerPort": PORT}],
                "envFrom": env_from,
                "volumeMounts": [{"name": "models", "mountPath": "/models"}],
                "readinessProbe": {
                    "httpGet": {"path": "/api/v1/health", "port": PORT},
                    "periodSeconds": 10,
                    "failureThreshold": 60,
                },
                "livenessProbe": {
                    "httpGet": {"path": "/api/v1/health", "port": PORT},
                    "initialDelaySeconds": 600,
                    "periodSeconds": 30,
                },
                "resources": {
                    "requests": {"cpu": "1", "memory": "3Gi"},
                    "limits": {"memory": "6Gi"},
                },
            }
        ],
        "volumes": [{"name": "models", "emptyDir": {}}],
    }
    if role is not None:
        account = k8s.core.v1.ServiceAccount(
            "service-account",
            metadata={
                "name": APP,
                "namespace": NAMESPACE,
                "annotations": {"eks.amazonaws.com/role-arn": role.arn},
            },
            opts=in_namespace,
        )
        pod_spec["serviceAccountName"] = account.metadata["name"]

    labels = {"app": APP}
    k8s.apps.v1.Deployment(
        "deployment",
        metadata={"name": APP, "namespace": NAMESPACE},
        spec={
            "replicas": 1,
            "selector": {"matchLabels": labels},
            "template": {"metadata": {"labels": labels}, "spec": pod_spec},
        },
        # The pod starts only once the model files are uploaded and the tables and stream exist.
        opts=pulumi.ResourceOptions(provider=provider, depends_on=needed),
    )

    annotations = {}
    service_spec = {
        "type": "LoadBalancer",
        "selector": labels,
        "ports": [{"port": PORT, "targetPort": PORT}],
    }
    if not local:
        # The app has no login, so on AWS it must be reachable only inside the VPC.
        annotations["service.beta.kubernetes.io/aws-load-balancer-scheme"] = "internal"
        annotations["service.beta.kubernetes.io/aws-load-balancer-internal"] = "true"
        # Fails closed: without the AWS Load Balancer Controller no load balancer is made.
        service_spec["loadBalancerClass"] = "service.k8s.aws/nlb"
    return k8s.core.v1.Service(
        "service",
        metadata={"name": APP, "namespace": NAMESPACE, "annotations": annotations},
        spec=service_spec,
        opts=in_namespace,
    )


def build(cfg):
    check_config(cfg)
    provider = aws_provider(cfg)
    bucket, uploads = model_bucket(provider, cfg)
    tables_by_name = tables(provider)
    kinesis_stream = stream(provider)
    wait_for = uploads + list(tables_by_name.values()) + [kinesis_stream]

    role = None
    if cfg["target"] == "aws":
        role = aws_extras(provider, cfg, bucket, tables_by_name, kinesis_stream)

    service = app(k8s_provider(cfg), cfg, bucket, wait_for, role)
    if cfg["target"] == "local":
        url = pulumi.Output.from_input(f"http://localhost:{PORT}")
    else:
        url = service.status.apply(
            lambda status: status["load_balancer"]["ingress"][0]["hostname"] if status else ""
        )
    return {
        "bucket": bucket.bucket,
        "tables": pulumi.Output.from_input([TABLE_TRANSACTIONS, TABLE_HISTORY, TABLE_META]),
        "stream": kinesis_stream.name,
        "url": url,
    }

"""The Pulumi program, run against Pulumi's mocks: nothing reaches a cloud or a cluster."""

import asyncio
import json

import pulumi
import pytest


class Recorder(pulumi.runtime.Mocks):
    def __init__(self):
        self.resources = []

    def new_resource(self, args):
        self.resources.append(args)
        outputs = dict(args.inputs)
        if args.typ == "aws:s3/bucket:Bucket":
            outputs["bucket"] = args.inputs.get("bucket") or f"{args.name}-generated"
        outputs.setdefault("arn", f"arn:aws:mock:::{args.name}")
        outputs.setdefault("name", args.name)
        return [f"{args.name}-id", outputs]

    def call(self, args):
        return {}


def run(cfg):
    # Pulumi's mocks need a current event loop; earlier tests (asyncio.run) leave none.
    asyncio.set_event_loop(asyncio.new_event_loop())
    mocks = Recorder()
    pulumi.runtime.set_mocks(mocks, preview=False)
    from infra import fraud_stack

    @pulumi.runtime.test
    def build():
        exports = fraud_stack.build(cfg)
        return pulumi.Output.all(*exports.values())

    build()
    return mocks.resources


def plain(value):
    # Pulumi's mocks wrap secret values (such as access keys) in a small dict.
    if isinstance(value, dict) and "value" in value:
        return value["value"]
    return value


def of_type(resources, typ):
    return [resource for resource in resources if resource.typ == typ]


def one(resources, typ):
    found = of_type(resources, typ)
    assert len(found) == 1, f"expected one {typ}, found {len(found)}"
    return found[0]


def model_files(tmp_path):
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    (adapter / "adapter_model.safetensors").write_bytes(b"a")
    base = tmp_path / "base"
    base.mkdir()
    (base / "config.json").write_text("{}")
    best = tmp_path / "best.json"
    best.write_text("{}")
    return {"adapterDir": str(adapter), "baseModelDir": str(base), "bestJson": str(best)}


@pytest.fixture
def local_cfg(tmp_path):
    cfg = {
        "target": "local",
        "region": "us-east-1",
        "image": "fraud-review:test",
        "localstackUrl": "http://localhost:4566",
        "podLocalstackUrl": "http://host.docker.internal:4566",
    }
    cfg.update(model_files(tmp_path))
    return cfg


@pytest.fixture
def aws_cfg(tmp_path):
    kubeconfig = tmp_path / "kubeconfig-test"
    kubeconfig.write_text("apiVersion: v1\n")
    cfg = {
        "target": "aws",
        "region": "eu-west-1",
        "image": "111111111111.dkr.ecr.eu-west-1.amazonaws.com/fraud-review:test",
        "kubeconfigPath": str(kubeconfig),
        "budgetUsd": "20",
        "budgetEmail": "alerts@example.com",
        "oidcProviderArn": "arn:aws:iam::111111111111:oidc-provider/oidc.example/id/TEST",
        "oidcProviderUrl": "oidc.example/id/TEST",
        "awsProfile": "fraud-personal",
        "kubeContext": "fraud-eks",
    }
    cfg.update(model_files(tmp_path))
    return cfg


def test_local_aws_provider_points_at_localstack(local_cfg):
    provider = one(run(local_cfg), "pulumi:providers:aws")
    assert "http://localhost:4566" in str(provider.inputs["endpoints"])
    assert str(provider.inputs["skipCredentialsValidation"]).lower() == "true"
    assert plain(provider.inputs["accessKey"]) == "test"


def test_local_k8s_provider_is_orbstack(local_cfg):
    provider = one(run(local_cfg), "pulumi:providers:kubernetes")
    assert provider.inputs["context"] == "orbstack"


def test_local_creates_bucket_tables_stream_and_app(local_cfg):
    resources = run(local_cfg)
    assert len(of_type(resources, "aws:s3/bucket:Bucket")) == 1
    assert len(of_type(resources, "aws:dynamodb/table:Table")) == 3
    assert len(of_type(resources, "aws:kinesis/stream:Stream")) == 1
    namespace = one(resources, "kubernetes:core/v1:Namespace")
    assert namespace.inputs["metadata"]["name"] == "fraud"
    one(resources, "kubernetes:apps/v1:Deployment")
    service = one(resources, "kubernetes:core/v1:Service")
    assert service.inputs["spec"]["ports"][0]["port"] == 8080
    assert of_type(resources, "aws:ecr/repository:Repository") == []
    assert of_type(resources, "aws:budgets/budget:Budget") == []


def test_local_uploads_model_files_with_the_keys_the_app_reads(local_cfg):
    objects = of_type(run(local_cfg), "aws:s3/bucketObjectv2:BucketObjectv2")
    keys = sorted(item.inputs["key"] for item in objects)
    assert keys == ["adapter/adapter_model.safetensors", "base/config.json", "best.json"]


def test_local_tables_match_the_app(local_cfg):
    tables = {}
    for table in of_type(run(local_cfg), "aws:dynamodb/table:Table"):
        tables[table.inputs["name"]] = table.inputs
    transactions = tables["fraud-transactions"]
    assert transactions["hashKey"] == "txn_id"
    index_names = sorted(index["name"] for index in transactions["globalSecondaryIndexes"])
    assert index_names == ["by_card", "recent"]
    assert tables["fraud-history"]["hashKey"] == "card_id"
    assert tables["fraud-history"]["rangeKey"] == "sort"
    assert tables["fraud-meta"]["hashKey"] == "name"


def test_local_pod_env_points_at_localstack(local_cfg):
    config_map = one(run(local_cfg), "kubernetes:core/v1:ConfigMap")
    data = config_map.inputs["data"]
    assert data["AWS_ENDPOINT_URL"] == "http://host.docker.internal:4566"
    assert data["STORE"] == "dynamodb"
    assert data["STREAM_SOURCE"] == "kinesis"
    assert data["MODEL_SOURCE"] == "s3"
    assert data["MODEL_BUCKET"] == "fraud-models-local"


def test_aws_has_no_endpoint_overrides_and_adds_extras(aws_cfg):
    resources = run(aws_cfg)
    provider = one(resources, "pulumi:providers:aws")
    assert "endpoints" not in provider.inputs
    assert "accessKey" not in provider.inputs
    one(resources, "aws:ecr/repository:Repository")
    one(resources, "aws:iam/role:Role")
    one(resources, "aws:budgets/budget:Budget")
    config_map = one(resources, "kubernetes:core/v1:ConfigMap")
    assert "AWS_ENDPOINT_URL" not in config_map.inputs["data"]
    assert of_type(resources, "kubernetes:core/v1:Secret") == []


def test_aws_service_is_internal(aws_cfg):
    service = one(run(aws_cfg), "kubernetes:core/v1:Service")
    annotations = service.inputs["metadata"]["annotations"]
    assert annotations["service.beta.kubernetes.io/aws-load-balancer-scheme"] == "internal"
    # Honoured by the in-tree cloud controller too, which ignores the scheme annotation.
    assert annotations["service.beta.kubernetes.io/aws-load-balancer-internal"] == "true"
    # Without the AWS Load Balancer Controller nothing is created, rather than a public ELB.
    assert service.inputs["spec"]["loadBalancerClass"] == "service.k8s.aws/nlb"


def test_local_service_has_no_load_balancer_class(local_cfg):
    service = one(run(local_cfg), "kubernetes:core/v1:Service")
    assert "loadBalancerClass" not in service.inputs["spec"]


def test_aws_policy_is_limited_to_the_app_resources(aws_cfg):
    policy = one(run(aws_cfg), "aws:iam/policy:Policy")
    document = json.loads(policy.inputs["policy"])
    for statement in document["Statement"]:
        assert statement["Resource"] != "*"


def test_missing_aws_setting_is_named(aws_cfg):
    del aws_cfg["kubeconfigPath"]
    with pytest.raises(ValueError, match="kubeconfigPath"):
        run(aws_cfg)


def test_deployment_waits_for_model_files_tables_stream_and_config(local_cfg, monkeypatch):
    from infra import fraud_stack

    captured = {}
    real_deployment = fraud_stack.k8s.apps.v1.Deployment

    def recording(name, opts=None, **kwargs):
        captured["depends_on"] = list(opts.depends_on or [])
        return real_deployment(name, opts=opts, **kwargs)

    monkeypatch.setattr(fraud_stack.k8s.apps.v1, "Deployment", recording)
    run(local_cfg)

    kinds = [type(resource).__name__ for resource in captured["depends_on"]]
    assert kinds.count("BucketObjectv2") == 3
    assert kinds.count("Table") == 3
    assert "Stream" in kinds
    assert "ConfigMap" in kinds
    assert "Secret" in kinds


def test_aws_provider_names_the_profile(aws_cfg):
    provider = one(run(aws_cfg), "pulumi:providers:aws")
    assert provider.inputs["profile"] == "fraud-personal"


def test_aws_k8s_provider_uses_the_named_context(aws_cfg):
    provider = one(run(aws_cfg), "pulumi:providers:kubernetes")
    assert provider.inputs["context"] == "fraud-eks"


def test_settings_run_the_aws_guards(tmp_path):
    from infra import fraud_stack

    values = {"target": "aws", "region": "eu-west-1"}
    with pytest.raises(SystemExit, match="AWS_PROFILE"):
        fraud_stack.settings(values.get, {})


def test_settings_take_personal_values_from_the_environment():
    from infra import fraud_stack

    values = {"target": "local", "image": "fraud-review:dev"}
    cfg = fraud_stack.settings(
        values.get, {"FRAUD_IMAGE": "fraud-review:abc1234", "FRAUD_BASE_MODEL_DIR": "/cache/base"}
    )
    assert cfg["image"] == "fraud-review:abc1234"
    assert cfg["baseModelDir"] == "/cache/base"

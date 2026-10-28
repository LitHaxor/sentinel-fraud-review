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


def export_names(cfg):
    asyncio.set_event_loop(asyncio.new_event_loop())
    pulumi.runtime.set_mocks(Recorder(), preview=False)
    from infra import fraud_stack

    names = []

    @pulumi.runtime.test
    def build():
        exports = fraud_stack.build(cfg)
        names.extend(sorted(exports))
        return pulumi.Output.all(*exports.values())

    build()
    return names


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


def model_files(folder):
    adapter = folder / "adapter"
    adapter.mkdir(parents=True)
    (adapter / "adapter_model.safetensors").write_bytes(b"a")
    base = folder / "base"
    base.mkdir()
    (base / "config.json").write_text("{}")
    best = folder / "best.json"
    best.write_text("{}")
    return {"adapterDir": str(adapter), "baseModelDir": str(base), "bestJson": str(best)}


@pytest.fixture
def local_cfg(tmp_path):
    cfg = {
        "target": "local",
        "region": "us-east-1",
        "localstackUrl": "http://localhost:4566",
    }
    cfg.update(model_files(tmp_path / cfg["target"]))
    return cfg


@pytest.fixture
def aws_cfg(tmp_path):
    cfg = {
        "target": "aws",
        "region": "eu-west-1",
        "budgetUsd": "20",
        "budgetEmail": "alerts@example.com",
        "oidcProviderArn": "arn:aws:iam::111111111111:oidc-provider/oidc.example/id/TEST",
        "oidcProviderUrl": "oidc.example/id/TEST",
        "awsProfile": "fraud-personal",
    }
    cfg.update(model_files(tmp_path / cfg["target"]))
    return cfg


def test_local_aws_provider_points_at_localstack(local_cfg):
    provider = one(run(local_cfg), "pulumi:providers:aws")
    assert "http://localhost:4566" in str(provider.inputs["endpoints"])
    assert str(provider.inputs["skipCredentialsValidation"]).lower() == "true"
    assert plain(provider.inputs["accessKey"]) == "test"


def test_local_creates_bucket_tables_and_stream(local_cfg):
    resources = run(local_cfg)
    assert len(of_type(resources, "aws:s3/bucket:Bucket")) == 1
    assert len(of_type(resources, "aws:dynamodb/table:Table")) == 3
    assert len(of_type(resources, "aws:kinesis/stream:Stream")) == 1
    assert of_type(resources, "aws:ecr/repository:Repository") == []
    assert of_type(resources, "aws:budgets/budget:Budget") == []


def test_pulumi_creates_no_kubernetes_resources(local_cfg, aws_cfg):
    # The app runs from the plain manifests in k8s/; Pulumi only sets up the infrastructure.
    for cfg in [local_cfg, aws_cfg]:
        for resource in run(cfg):
            assert not resource.typ.startswith("kubernetes:"), resource.typ
            assert resource.typ != "pulumi:providers:kubernetes"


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


def test_aws_has_no_endpoint_overrides_and_adds_extras(aws_cfg):
    resources = run(aws_cfg)
    provider = one(resources, "pulumi:providers:aws")
    assert "endpoints" not in provider.inputs
    assert "accessKey" not in provider.inputs
    one(resources, "aws:ecr/repository:Repository")
    one(resources, "aws:iam/role:Role")
    one(resources, "aws:budgets/budget:Budget")


def test_aws_role_trusts_the_app_service_account(aws_cfg):
    role = one(run(aws_cfg), "aws:iam/role:Role")
    trust = json.loads(role.inputs["assumeRolePolicy"])
    condition = trust["Statement"][0]["Condition"]["StringEquals"]
    assert "system:serviceaccount:fraud:fraud-review" in condition.values()


def test_aws_policy_is_limited_to_the_app_resources(aws_cfg):
    policy = one(run(aws_cfg), "aws:iam/policy:Policy")
    document = json.loads(policy.inputs["policy"])
    for statement in document["Statement"]:
        assert statement["Resource"] != "*"


def test_exports_hold_what_the_manifests_need(local_cfg, aws_cfg):
    assert export_names(local_cfg) == ["bucket", "stream", "tables"]
    assert export_names(aws_cfg) == ["bucket", "repository_url", "role_arn", "stream", "tables"]


def test_missing_aws_setting_is_named(aws_cfg):
    del aws_cfg["oidcProviderArn"]
    with pytest.raises(ValueError, match="oidcProviderArn"):
        run(aws_cfg)


def test_aws_provider_names_the_profile(aws_cfg):
    provider = one(run(aws_cfg), "pulumi:providers:aws")
    assert provider.inputs["profile"] == "fraud-personal"


def test_settings_run_the_aws_guards(tmp_path):
    from infra import fraud_stack

    values = {"target": "aws", "region": "eu-west-1"}
    with pytest.raises(SystemExit, match="AWS_PROFILE"):
        fraud_stack.settings(values.get, {})


def test_settings_take_personal_values_from_the_environment():
    from infra import fraud_stack

    values = {"target": "local"}
    cfg = fraud_stack.settings(values.get, {"FRAUD_BASE_MODEL_DIR": "/cache/base"})
    assert cfg["baseModelDir"] == "/cache/base"

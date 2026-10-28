"""The plain Kubernetes manifests in k8s/: read as YAML, no cluster needed."""

import copy
from pathlib import Path

import yaml

from infra import fraud_stack

ROOT = Path(__file__).resolve().parent.parent
LOCALSTACK_IMAGE = "localstack/localstack:2026.11.3"


def load(folder):
    docs = []
    for path in sorted((ROOT / folder).glob("*.yaml")):
        for doc in yaml.safe_load_all(path.read_text()):
            if doc:
                docs.append(doc)
    return docs


def of_kind(docs, kind):
    return [doc for doc in docs if doc["kind"] == kind]


def one(docs, kind):
    found = of_kind(docs, kind)
    assert len(found) == 1, f"expected one {kind}, found {len(found)}"
    return found[0]


def container(deployment):
    containers = deployment["spec"]["template"]["spec"]["containers"]
    assert len(containers) == 1
    return containers[0]


# ---------------------------------------------------------------- local app


def test_local_app_has_the_standard_objects():
    kinds = sorted({doc["kind"] for doc in load("k8s/local")})
    assert kinds == [
        "ConfigMap",
        "Deployment",
        "HorizontalPodAutoscaler",
        "Namespace",
        "Secret",
        "Service",
        "ServiceAccount",
    ]


def test_local_app_runs_in_the_fraud_namespace_under_restricted_pod_security():
    docs = load("k8s/local")
    namespace = one(docs, "Namespace")
    assert namespace["metadata"]["name"] == "fraud"
    assert namespace["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] == "restricted"
    for doc in docs:
        if doc["kind"] != "Namespace":
            assert doc["metadata"]["namespace"] == "fraud", doc["kind"]


def test_local_deployment_runs_the_local_image_as_one_safe_replica():
    deployment = one(load("k8s/local"), "Deployment")
    spec = deployment["spec"]
    app = container(deployment)
    assert app["image"] == "fraud-review:local"
    assert app["imagePullPolicy"] == "IfNotPresent"
    assert spec["replicas"] == 1
    # Never two consumers on the stream at once, not even during an update.
    assert spec["strategy"]["type"] == "Recreate"
    assert spec["template"]["spec"]["serviceAccountName"] == "fraud-review"
    refs = app["envFrom"]
    assert {"configMapRef": {"name": "fraud-review-config"}} in refs
    assert {"secretRef": {"name": "fraud-review-aws"}} in refs


def test_local_deployment_has_probes_resources_and_a_restricted_security_context():
    app = container(one(load("k8s/local"), "Deployment"))
    for probe in ["startupProbe", "readinessProbe", "livenessProbe"]:
        assert app[probe]["httpGet"] == {"path": "/api/v1/health", "port": 8080}
        assert app[probe]["timeoutSeconds"] >= 5
    assert set(app["resources"]["requests"]) == {"cpu", "memory"}
    assert "memory" in app["resources"]["limits"]
    security = app["securityContext"]
    assert security["runAsNonRoot"] is True
    assert security["allowPrivilegeEscalation"] is False
    assert security["capabilities"]["drop"] == ["ALL"]
    assert security["seccompProfile"]["type"] == "RuntimeDefault"


def test_local_config_points_at_localstack_inside_the_cluster():
    data = one(load("k8s/local"), "ConfigMap")["data"]
    assert data["STORE"] == "dynamodb"
    assert data["STREAM_SOURCE"] == "kinesis"
    assert data["MODEL_SOURCE"] == "s3"
    assert data["MODEL_BUCKET"] == "fraud-models-local"
    assert data["AWS_ENDPOINT_URL"] == "http://localstack.localstack.svc.cluster.local:4566"
    # The names Pulumi creates.
    assert data["TABLE_TRANSACTIONS"] == fraud_stack.TABLE_TRANSACTIONS
    assert data["TABLE_HISTORY"] == fraud_stack.TABLE_HISTORY
    assert data["TABLE_META"] == fraud_stack.TABLE_META
    assert data["STREAM_NAME"] == fraud_stack.STREAM


def test_local_secret_holds_only_localstacks_fake_keys():
    secret = one(load("k8s/local"), "Secret")
    assert secret["stringData"] == {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}


def test_service_selects_the_deployment_pods():
    docs = load("k8s/local")
    deployment = one(docs, "Deployment")
    service = one(docs, "Service")
    assert service["spec"]["selector"] == deployment["spec"]["template"]["metadata"]["labels"]
    assert service["spec"]["type"] == "LoadBalancer"
    assert service["spec"]["ports"][0]["port"] == 8080
    assert service["spec"]["ports"][0]["targetPort"] == 8080


def test_hpa_targets_the_deployment_and_stays_at_one_replica():
    # One replica until the stream consumer and the websocket broadcast move out of the pod.
    docs = load("k8s/local")
    hpa = one(docs, "HorizontalPodAutoscaler")
    target = hpa["spec"]["scaleTargetRef"]
    assert target == {"apiVersion": "apps/v1", "kind": "Deployment", "name": "fraud-review"}
    assert hpa["spec"]["minReplicas"] == 1
    assert hpa["spec"]["maxReplicas"] == 1
    assert hpa["spec"]["metrics"][0]["resource"]["name"] == "cpu"


# ---------------------------------------------------------------- LocalStack


def test_localstack_runs_in_its_own_namespace_and_answers_on_4566():
    docs = load("k8s/local/localstack")
    assert one(docs, "Namespace")["metadata"]["name"] == "localstack"
    deployment = one(docs, "Deployment")
    localstack = container(deployment)
    assert localstack["image"] == LOCALSTACK_IMAGE
    assert localstack["readinessProbe"]["httpGet"] == {"path": "/_localstack/health", "port": 4566}
    service = one(docs, "Service")
    assert service["metadata"]["name"] == "localstack"
    assert service["spec"]["type"] == "LoadBalancer"
    assert service["spec"]["ports"][0]["port"] == 4566
    assert service["spec"]["selector"] == deployment["spec"]["template"]["metadata"]["labels"]


def test_the_localstack_token_comes_from_a_secret_never_from_the_manifest():
    localstack = container(one(load("k8s/local/localstack"), "Deployment"))
    token = [env for env in localstack["env"] if env["name"] == "LOCALSTACK_AUTH_TOKEN"][0]
    assert "value" not in token
    assert token["valueFrom"]["secretKeyRef"] == {
        "name": "localstack-auth",
        "key": "LOCALSTACK_AUTH_TOKEN",
    }
    assert of_kind(load("k8s/local/localstack"), "Secret") == []


# ---------------------------------------------------------------- AWS


def test_aws_app_has_the_standard_objects_and_no_keys():
    kinds = sorted({doc["kind"] for doc in load("k8s/aws")})
    assert kinds == [
        "ConfigMap",
        "Deployment",
        "HorizontalPodAutoscaler",
        "Namespace",
        "Service",
        "ServiceAccount",
    ]


def test_aws_values_come_from_pulumi_placeholders():
    docs = load("k8s/aws")
    account = one(docs, "ServiceAccount")
    assert account["metadata"]["annotations"]["eks.amazonaws.com/role-arn"] == "${ROLE_ARN}"
    assert container(one(docs, "Deployment"))["image"] == "${IMAGE}"
    data = one(docs, "ConfigMap")["data"]
    assert data["MODEL_BUCKET"] == "${MODEL_BUCKET}"
    assert data["AWS_REGION"] == "${AWS_REGION}"
    assert "AWS_ENDPOINT_URL" not in data


def test_aws_service_is_internal_and_fails_closed():
    service = one(load("k8s/aws"), "Service")
    annotations = service["metadata"]["annotations"]
    assert annotations["service.beta.kubernetes.io/aws-load-balancer-scheme"] == "internal"
    assert annotations["service.beta.kubernetes.io/aws-load-balancer-internal"] == "true"
    assert service["spec"]["loadBalancerClass"] == "service.k8s.aws/nlb"


def test_local_and_aws_deployments_differ_only_in_image_and_keys():
    local = copy.deepcopy(one(load("k8s/local"), "Deployment"))
    aws = copy.deepcopy(one(load("k8s/aws"), "Deployment"))
    for deployment in [local, aws]:
        app = container(deployment)
        app.pop("image")
        app.pop("imagePullPolicy")
        app["envFrom"] = [ref for ref in app["envFrom"] if "secretRef" not in ref]
    assert local == aws

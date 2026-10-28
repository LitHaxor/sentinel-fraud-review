from pathlib import Path

import pytest

from infra import guards


def test_local_refuses_without_orbstack_context():
    with pytest.raises(SystemExit, match="orbstack"):
        guards.check_local(["gke_prod", "eks_prod"], localstack_ok=True)


def test_local_refuses_without_localstack():
    with pytest.raises(SystemExit, match="LocalStack"):
        guards.check_local(["orbstack", "gke_prod"], localstack_ok=False)


def test_local_accepts_orbstack_and_localstack():
    guards.check_local(["gke_prod", "orbstack"], localstack_ok=True)


def safe_aws_env(tmp_path):
    kubeconfig = tmp_path / "kubeconfig-eks"
    kubeconfig.write_text("apiVersion: v1\n")
    return {
        "AWS_PROFILE": "fraud-personal",
        "CONFIRM_REAL_AWS": "yes",
        "FRAUD_KUBECONFIG": str(kubeconfig),
    }


def test_aws_refuses_missing_profile():
    with pytest.raises(SystemExit, match="AWS_PROFILE"):
        guards.check_aws({"CONFIRM_REAL_AWS": "yes"})


def test_aws_refuses_default_profile():
    with pytest.raises(SystemExit, match="default"):
        guards.check_aws({"AWS_PROFILE": "default", "CONFIRM_REAL_AWS": "yes"})


def test_aws_refuses_without_confirm(tmp_path):
    env = safe_aws_env(tmp_path)
    del env["CONFIRM_REAL_AWS"]
    with pytest.raises(SystemExit, match="CONFIRM_REAL_AWS"):
        guards.check_aws(env)


def test_aws_accepts_named_profile_with_confirm_and_own_kubeconfig(tmp_path):
    guards.check_aws(safe_aws_env(tmp_path))


def test_aws_refuses_access_key_variables(tmp_path):
    # AWS SDKs prefer these over AWS_PROFILE, so another account's keys could slip in.
    env = safe_aws_env(tmp_path)
    env["AWS_ACCESS_KEY_ID"] = "AKIA-something"
    with pytest.raises(SystemExit, match="AWS_ACCESS_KEY_ID"):
        guards.check_aws(env)


def test_aws_infrastructure_does_not_need_a_kubeconfig(tmp_path):
    # Pulumi only creates AWS resources now; the kubeconfig matters when the manifests are applied.
    env = safe_aws_env(tmp_path)
    del env["FRAUD_KUBECONFIG"]
    guards.check_aws(env)


def test_kubeconfig_is_required_for_the_aws_manifests(tmp_path):
    with pytest.raises(SystemExit, match="FRAUD_KUBECONFIG"):
        guards.check_kubeconfig({})


def test_the_default_kubeconfig_is_refused(tmp_path):
    # ~/.kube/config holds other clusters, production among them.
    with pytest.raises(SystemExit, match="kubeconfig"):
        guards.check_kubeconfig({"FRAUD_KUBECONFIG": str(Path.home() / ".kube" / "config")})


def test_a_cluster_specific_kubeconfig_is_accepted(tmp_path):
    guards.check_kubeconfig(safe_aws_env(tmp_path))


def test_token_required_and_never_echoed(tmp_path):
    with pytest.raises(SystemExit) as refusal:
        guards.check_token({}, tmp_path / ".env")
    assert "LOCALSTACK_AUTH_TOKEN" in str(refusal.value)


def test_token_from_environment(tmp_path):
    guards.check_token({"LOCALSTACK_AUTH_TOKEN": "ls-secret-value"}, tmp_path / ".env")


def test_token_from_dotenv_file(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("OTHER=1\nLOCALSTACK_AUTH_TOKEN=ls-secret-value\n")
    guards.check_token({}, dotenv)


def test_empty_token_in_dotenv_is_refused(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("LOCALSTACK_AUTH_TOKEN=\n")
    with pytest.raises(SystemExit, match="LOCALSTACK_AUTH_TOKEN"):
        guards.check_token({}, dotenv)


def test_context_guard_refuses_without_orbstack():
    with pytest.raises(SystemExit, match="orbstack"):
        guards.check_context(["gke_prod", "eks_prod"])


def test_context_guard_accepts_orbstack():
    guards.check_context(["gke_prod", "orbstack"])

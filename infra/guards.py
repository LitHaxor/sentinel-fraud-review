"""Checks that run before any kubectl, docker or Pulumi command in the Makefile.

    python -m infra.guards token   LocalStack auth token is set (never printed)
    python -m infra.guards context kube context "orbstack" exists
    python -m infra.guards local   kube context "orbstack" exists and LocalStack answers
    python -m infra.guards aws     a named AWS profile (not "default") and CONFIRM_REAL_AWS=yes
    python -m infra.guards aws-k8s the above, plus the EKS cluster's own kubeconfig

Each check stops with a one-line reason instead of letting a command reach the wrong
cluster or account.
"""

import os
import subprocess
import sys
import urllib.request
from pathlib import Path

LOCALSTACK_HEALTH = "http://localhost:4566/_localstack/health"
DOTENV = Path(__file__).resolve().parent.parent / ".env"


def check_context(contexts):
    if "orbstack" not in contexts:
        raise SystemExit(
            "refusing: no kube context named orbstack. Turn on OrbStack's Kubernetes first."
        )


def check_local(contexts, localstack_ok):
    check_context(contexts)
    if not localstack_ok:
        raise SystemExit(
            f"refusing: LocalStack does not answer at {LOCALSTACK_HEALTH}. Run make localstack-up."
        )


KEY_VARIABLES = ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"]
DEFAULT_KUBECONFIG = Path.home() / ".kube" / "config"


def check_aws(env):
    profile = env.get("AWS_PROFILE", "")
    if not profile:
        raise SystemExit("refusing: set AWS_PROFILE to this project's personal profile.")
    if profile == "default":
        raise SystemExit("refusing: AWS_PROFILE=default is never used for this project.")
    for variable in KEY_VARIABLES:
        # AWS SDKs prefer these over AWS_PROFILE, so they could point at another account.
        if env.get(variable):
            raise SystemExit(f"refusing: unset {variable}; credentials come only from AWS_PROFILE.")
    if env.get("CONFIRM_REAL_AWS") != "yes":
        raise SystemExit("refusing: this touches real AWS. Set CONFIRM_REAL_AWS=yes to go ahead.")


def check_kubeconfig(env):
    """Before applying k8s/aws/: only the EKS cluster's own kubeconfig, never ~/.kube/config."""
    kubeconfig = env.get("FRAUD_KUBECONFIG", "")
    if not kubeconfig:
        raise SystemExit("refusing: set FRAUD_KUBECONFIG to the EKS cluster's own kubeconfig file.")
    if Path(kubeconfig).expanduser().resolve() == DEFAULT_KUBECONFIG.resolve():
        raise SystemExit(
            "refusing: ~/.kube/config holds other clusters; use a kubeconfig for this cluster only."
        )


def token_in_dotenv(dotenv):
    if not dotenv.exists():
        return False
    for line in dotenv.read_text().splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "LOCALSTACK_AUTH_TOKEN" and value.strip():
            return True
    return False


def check_token(env, dotenv):
    if env.get("LOCALSTACK_AUTH_TOKEN"):
        return
    if token_in_dotenv(dotenv):
        return
    raise SystemExit(
        "refusing: LOCALSTACK_AUTH_TOKEN is not set. Export it or put it in .env (never in git)."
    )


def kube_contexts():
    # Reads the local kubeconfig only; it does not contact any cluster.
    result = subprocess.run(
        ["kubectl", "config", "get-contexts", "-o", "name"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.split()


def localstack_answers():
    try:
        with urllib.request.urlopen(LOCALSTACK_HEALTH, timeout=3) as response:
            return response.status == 200
    except OSError:
        return False


def main(argv):
    check = argv[1] if len(argv) > 1 else ""
    if check == "token":
        check_token(os.environ, DOTENV)
    elif check == "context":
        check_context(kube_contexts())
    elif check == "local":
        check_local(kube_contexts(), localstack_answers())
    elif check == "aws":
        check_aws(os.environ)
    elif check == "aws-k8s":
        check_aws(os.environ)
        check_kubeconfig(os.environ)
    else:
        raise SystemExit("usage: python -m infra.guards token|context|local|aws|aws-k8s")
    print(f"guard {check}: ok")


if __name__ == "__main__":
    main(sys.argv)

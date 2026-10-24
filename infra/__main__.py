"""Pulumi entry point: read the stack's settings and build it (see fraud_stack.py)."""

import os

import fraud_stack
import pulumi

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

config = pulumi.Config("fraud")
cfg = {}
for key in KEYS:
    cfg[key] = config.get(key)
for key, variable in FROM_ENVIRONMENT.items():
    if os.environ.get(variable):
        cfg[key] = os.environ[variable]

for name, value in fraud_stack.build(cfg).items():
    pulumi.export(name, value)

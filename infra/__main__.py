"""Pulumi entry point: read the stack's settings and build it (see fraud_stack.py)."""

import os

import fraud_stack
import pulumi

cfg = fraud_stack.settings(pulumi.Config("fraud").get, os.environ)
for name, value in fraud_stack.build(cfg).items():
    pulumi.export(name, value)

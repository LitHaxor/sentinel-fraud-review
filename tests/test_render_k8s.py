from pathlib import Path

import pytest
import yaml

from scripts.render_k8s import fill, render, values_from_outputs

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = {
    "bucket": "fraud-models-abc123",
    "repository_url": "111111111111.dkr.ecr.eu-west-1.amazonaws.com/fraud-review",
    "role_arn": "arn:aws:iam::111111111111:role/app-role-1234",
    "stream": "fraud-transactions",
    "tables": ["fraud-transactions", "fraud-history", "fraud-meta"],
}


def test_values_come_from_the_pulumi_outputs():
    values = values_from_outputs(OUTPUTS, "1.0.0", "eu-west-1")
    assert values == {
        "IMAGE": "111111111111.dkr.ecr.eu-west-1.amazonaws.com/fraud-review:1.0.0",
        "ROLE_ARN": "arn:aws:iam::111111111111:role/app-role-1234",
        "MODEL_BUCKET": "fraud-models-abc123",
        "AWS_REGION": "eu-west-1",
    }


def test_render_fills_every_placeholder_in_the_aws_manifests(tmp_path):
    values = values_from_outputs(OUTPUTS, "1.0.0", "eu-west-1")

    names = render(ROOT / "k8s" / "aws", tmp_path, values)

    assert "30-deployment.yaml" in names
    for name in names:
        text = (tmp_path / name).read_text()
        assert "${" not in text
        list(yaml.safe_load_all(text))  # still valid YAML
    assert "fraud-review:1.0.0" in (tmp_path / "30-deployment.yaml").read_text()


def test_a_missing_value_is_named():
    with pytest.raises(ValueError, match="ROLE_ARN"):
        fill("role: ${ROLE_ARN}\nimage: ${IMAGE}\n", {"IMAGE": "x"})

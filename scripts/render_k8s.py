"""Fill the ${...} placeholders in k8s/aws/ from Pulumi's outputs.

    pulumi stack output --json --stack aws > build/aws-outputs.json
    python scripts/render_k8s.py build/aws-outputs.json <image tag> <region> build/k8s/aws

The filled copies go to build/ (gitignored), so account-specific values never enter git.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def values_from_outputs(outputs, tag, region):
    return {
        "IMAGE": f"{outputs['repository_url']}:{tag}",
        "ROLE_ARN": outputs["role_arn"],
        "MODEL_BUCKET": outputs["bucket"],
        "AWS_REGION": region,
    }


def fill(text, values):
    for name, value in values.items():
        text = text.replace("${" + name + "}", value)
    left = sorted(set(re.findall(r"\$\{[A-Z_]+\}", text)))
    if left:
        raise ValueError(f"no value for {', '.join(left)}")
    return text


def render(source, dest, values):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    names = []
    for path in sorted(Path(source).glob("*.yaml")):
        (dest / path.name).write_text(fill(path.read_text(), values))
        names.append(path.name)
    return names


def main(outputs_file, tag, region, dest):
    outputs = json.loads(Path(outputs_file).read_text())
    names = render(ROOT / "k8s" / "aws", dest, values_from_outputs(outputs, tag, region))
    print(f"wrote {len(names)} manifests to {dest}")


if __name__ == "__main__":
    main(*sys.argv[1:5])

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def pins(path):
    result = {}
    for line in (ROOT / path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            name, version = line.split("==")
            result[name] = version
    return result


def test_app_requirements_match_dev_pins():
    dev = pins("requirements/dev.txt")
    app = pins("requirements/app.txt")
    assert len(app) > 0
    for name, version in app.items():
        assert (
            dev.get(name) == version
        ), f"{name} is {version} in app.txt but {dev.get(name)} in dev.txt"


def test_app_requirements_have_what_the_app_imports():
    app = pins("requirements/app.txt")
    for name in ["fastapi", "uvicorn[standard]", "transformers", "peft", "langgraph", "boto3"]:
        assert name in app


def test_dockerfile_runs_non_root_on_8080():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "FROM python:3.12-slim" in dockerfile
    assert "USER app" in dockerfile
    assert '--port", "8080"' in dockerfile
    assert "torch==2.16.0" in dockerfile


def test_dockerignore_excludes_data():
    ignored = (ROOT / ".dockerignore").read_text().split()
    for name in ["datasets", "notebooks", ".venv", "docs", "models"]:
        assert name in ignored


def test_env_example_lists_settings_without_values():
    example = (ROOT / ".env.example").read_text()
    assert "LOCALSTACK_AUTH_TOKEN" in example
    for line in example.splitlines():
        line = line.strip()
        if line.startswith("#") and "=" in line:
            line = line.lstrip("# ")
        if "=" in line and not line.startswith("#"):
            name, value = line.split("=", 1)
            assert value == "", f"{name} has a value in .env.example"


def test_env_is_ignored_and_example_is_not():
    import subprocess

    ignored = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=ROOT)
    example = subprocess.run(["git", "check-ignore", "-q", ".env.example"], cwd=ROOT)
    assert ignored.returncode == 0
    assert example.returncode == 1


def test_localstack_container_is_removed_when_it_stops():
    # After a reboot the stopped container would otherwise block `make localstack-up`.
    makefile = (ROOT / "Makefile").read_text()
    run_lines = [
        line
        for line in makefile.splitlines()
        if " run " in line and "--name fraud-localstack" in line
    ]
    assert len(run_lines) == 1
    assert "--rm" in run_lines[0]


def test_pulumi_state_backend_is_pinned_to_the_local_folder():
    # PULUMI_BACKEND_URL in the environment would otherwise override infra/Pulumi.yaml.
    makefile = (ROOT / "Makefile").read_text()
    assert "PULUMI_BACKEND_URL=file://./.pulumi-state" in makefile

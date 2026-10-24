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

import json

import boto3
import pytest

from apps import configs
from apps.core import model
from tests.apps.aws_fixtures import REGION, fake_aws  # noqa: F401

BEST = {"name": "qwen2.5-0.5b", "base_model": "Qwen/Qwen2.5-0.5B-Instruct", "hold_threshold": 0.55}


@pytest.fixture
def bucket(fake_aws, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(configs, "MODEL_SOURCE", "s3")
    monkeypatch.setattr(configs, "MODEL_BUCKET", "fraud-models-test")
    monkeypatch.setattr(configs, "MODEL_CACHE_DIR", tmp_path / "models")
    s3 = boto3.client("s3", region_name=REGION)
    s3.create_bucket(Bucket="fraud-models-test")
    s3.put_object(Bucket="fraud-models-test", Key="best.json", Body=json.dumps(BEST))
    s3.put_object(Bucket="fraud-models-test", Key="adapter/adapter_model.safetensors", Body=b"a")
    s3.put_object(Bucket="fraud-models-test", Key="adapter/adapter_config.json", Body=b"{}")
    s3.put_object(Bucket="fraud-models-test", Key="base/config.json", Body=b"{}")
    s3.put_object(Bucket="fraud-models-test", Key="base/model.safetensors", Body=b"w")
    model._loaded.clear()
    yield tmp_path / "models"
    model._loaded.clear()


def test_fetch_downloads_every_object(bucket):
    folder = model.fetch_model_files()

    assert folder == bucket
    assert (bucket / "best.json").exists()
    assert (bucket / "adapter" / "adapter_model.safetensors").read_bytes() == b"a"
    assert (bucket / "base" / "config.json").exists()


def test_fetch_skips_existing_files(bucket):
    (bucket / "base").mkdir(parents=True)
    (bucket / "base" / "config.json").write_text("already here")

    model.fetch_model_files()

    assert (bucket / "base" / "config.json").read_text() == "already here"


def test_s3_mode_reads_settings_from_the_cache(bucket):
    model.fetch_model_files()
    assert model.settings()["name"] == "qwen2.5-0.5b"


def test_s3_mode_loads_the_model_from_the_cache(bucket, monkeypatch):
    model.fetch_model_files()
    calls = []

    def fake_load(base_model, adapter_dir=None, device=None):
        calls.append((base_model, adapter_dir))
        return "tokenizer", "model"

    monkeypatch.setattr(model.llm, "load", fake_load)
    model._load()

    assert calls == [(str(bucket / "base"), bucket / "adapter")]


def test_missing_bucket_is_named(fake_aws, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(configs, "MODEL_SOURCE", "s3")
    monkeypatch.setattr(configs, "MODEL_BUCKET", "no-such-bucket")
    monkeypatch.setattr(configs, "MODEL_CACHE_DIR", tmp_path)
    with pytest.raises(RuntimeError, match="missing S3 bucket: no-such-bucket"):
        model.fetch_model_files()


def test_missing_model_file_is_named(bucket):
    # The base weights are still uploading (or the upload failed): refuse to start.
    boto3.client("s3", region_name=REGION).delete_object(
        Bucket="fraud-models-test", Key="base/model.safetensors"
    )
    with pytest.raises(
        RuntimeError, match="missing model file in s3://fraud-models-test: base/model.safetensors"
    ):
        model.fetch_model_files()


@pytest.fixture
def baked_folder(monkeypatch, tmp_path):
    # The bundle image: model files already in the folder, nothing to download.
    folder = tmp_path / "models"
    for key in model.REQUIRED_FILES:
        path = folder / key
        path.parent.mkdir(parents=True, exist_ok=True)
        baked = dict(BEST, name="baked-model")
        path.write_text(json.dumps(baked) if key == "best.json" else "x")
    monkeypatch.setattr(configs, "MODEL_SOURCE", "dir")
    monkeypatch.setattr(configs, "MODEL_CACHE_DIR", folder)
    model._loaded.clear()
    yield folder
    model._loaded.clear()


def test_dir_mode_reads_settings_from_the_folder(baked_folder):
    assert model.settings()["name"] == "baked-model"


def test_dir_mode_loads_the_model_from_the_folder(baked_folder, monkeypatch):
    calls = []

    def fake_load(base_model, adapter_dir=None, device=None):
        calls.append((base_model, adapter_dir))
        return "tokenizer", "model"

    monkeypatch.setattr(model.llm, "load", fake_load)
    model._load()
    assert calls == [(str(baked_folder / "base"), baked_folder / "adapter")]


def test_dir_mode_names_a_missing_file(baked_folder):
    (baked_folder / "adapter" / "adapter_model.safetensors").unlink()
    with pytest.raises(
        RuntimeError, match="missing model file in .*adapter/adapter_model.safetensors"
    ):
        model.check_model_files()

import json

import pytest

from scripts.package_model import assemble


@pytest.fixture
def sources(tmp_path):
    best = tmp_path / "best.json"
    best.write_text(json.dumps({"name": "qwen2.5-0.5b"}))
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    (adapter / "adapter_config.json").write_text("{}")
    (adapter / "adapter_model.safetensors").write_bytes(b"adapter")
    # The Hugging Face cache stores snapshot files as symlinks into blobs/.
    blobs = tmp_path / "blobs"
    blobs.mkdir()
    (blobs / "weights").write_bytes(b"weights")
    base = tmp_path / "snapshot"
    base.mkdir()
    (base / "config.json").write_text("{}")
    (base / "model.safetensors").symlink_to(blobs / "weights")
    return best, adapter, base


def test_assemble_lays_out_the_folder_the_app_reads(sources, tmp_path):
    best, adapter, base = sources
    dest = tmp_path / "out"

    keys = assemble(dest, best, adapter, base)

    assert keys == [
        "adapter/adapter_config.json",
        "adapter/adapter_model.safetensors",
        "base/config.json",
        "base/model.safetensors",
        "best.json",
    ]
    # Symlinks are followed: the image gets real files, not links into a cache.
    weights = dest / "base" / "model.safetensors"
    assert not weights.is_symlink()
    assert weights.read_bytes() == b"weights"


def test_assemble_replaces_an_old_folder(sources, tmp_path):
    best, adapter, base = sources
    dest = tmp_path / "out"
    (dest / "base").mkdir(parents=True)
    (dest / "base" / "stale.bin").write_text("old")

    assemble(dest, best, adapter, base)

    assert not (dest / "base" / "stale.bin").exists()

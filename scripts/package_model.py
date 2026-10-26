"""Lay out the model files the way the app reads them, for the bundle image.

    python scripts/package_model.py build/model

writes build/model/best.json, build/model/adapter/... and build/model/base/... from
models/best.json, the committed adapter, and the base model from the Hugging Face cache
(downloaded once if missing). The Dockerfile's bundle target copies that folder to /models.
"""

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def copy_folder(source, target):
    target.mkdir(parents=True)
    copied = []
    for path in sorted(Path(source).iterdir()):
        if path.is_file():
            # copyfile follows symlinks, so the image gets real files, not links into a cache.
            shutil.copyfile(path, target / path.name)
            copied.append(path.name)
    return copied


def assemble(dest, best_json, adapter_dir, base_dir):
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    keys = []
    for name in copy_folder(adapter_dir, dest / "adapter"):
        keys.append(f"adapter/{name}")
    for name in copy_folder(base_dir, dest / "base"):
        keys.append(f"base/{name}")
    shutil.copyfile(best_json, dest / "best.json")
    keys.append("best.json")
    return sorted(keys)


def main(dest):
    from huggingface_hub import snapshot_download

    best_json = ROOT / "models" / "best.json"
    best = json.loads(best_json.read_text())
    base_dir = snapshot_download(best["base_model"])
    keys = assemble(dest, best_json, ROOT / best["adapter"], base_dir)
    print(f"wrote {len(keys)} files to {dest}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "build/model")

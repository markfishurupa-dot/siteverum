"""Provision the pinned Meridian ONNX file without loading or executing it."""
import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
MODEL = json.loads((ROOT / "modules/privacy-protection/manifest.yaml").read_text(encoding="utf-8"))["model"]


def install(directory):
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / MODEL["path"]
    if target.is_file() and target.stat().st_size == MODEL["bytes"]:
        with target.open("rb") as existing:
            if hashlib.file_digest(existing, "sha256").hexdigest() == MODEL["sha256"]:
                return target
    temporary = None
    try:
        with urlopen(MODEL["url"] + "?download=true", timeout=60) as response, tempfile.NamedTemporaryFile(
                dir=directory, delete=False) as download:
            temporary = Path(download.name)
            digest = hashlib.sha256()
            size = 0
            while block := response.read(1024 * 1024):
                size += len(block)
                if size > MODEL["bytes"]:
                    raise ValueError("Download exceeds the pinned model size")
                digest.update(block)
                download.write(block)
            if size != MODEL["bytes"] or digest.hexdigest() != MODEL["sha256"]:
                raise ValueError("Model failed size or SHA-256 verification")
            download.flush()
            os.fsync(download.fileno())
        temporary.chmod(0o644)
        temporary.replace(target)
        return target
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "deploy/module-models")
    args = parser.parse_args()
    print(install(args.directory))

"""SiteVerum pre-publication entry point."""
import json
import os
import sys
import time
from pathlib import Path

from privacy_detector import MeridianDetector
from privacy_images import open_photo, render, save_jpeg, settings, sha256


def write(path, value):
    path.write_text(json.dumps(value, allow_nan=False, separators=(",", ":")), encoding="utf-8")


def process(source, output, execution, detector_factory=MeridianDetector):
    frames = json.loads((source / "manifest.json").read_text(encoding="utf-8"))["frames"]
    config = settings(execution["parameters"])
    model = execution["model"]
    detector = None
    files, derivatives, failures = {}, [], []
    counts = dict(faces=0, license_plates=0, failed=0, processed=0, reused=0, total=len(frames),
                  model=model["name"], device=None, elapsed_seconds=0)
    progress_file = os.environ.get("SV_MODULE_PROGRESS")
    started = time.monotonic()
    try:
        for index, frame in enumerate(frames, 1):
            if frame.get("privacy_reuse"):
                counts["reused"] += 1
                counts["faces"] += frame["privacy_reuse"]["faces"]
                counts["license_plates"] += frame["privacy_reuse"]["license_plates"]
            else:
                if detector is None:
                    detector = detector_factory(Path(__file__).parent / model["path"], config,
                                                os.environ.get("SV_MODULE_ENABLE_GPU", "1") == "1")
                sequence = frame["sequence"]
                relative = f"images/{sequence:06d}.jpg"
                try:
                    with open_photo(source / frame["image_path"]) as photo:
                        boxes = detector.detect(photo)
                        with render(photo, boxes, config) as protected:
                            checksum = save_jpeg(protected, output / relative)
                        width, height = photo.size
                except (ValueError, OSError, RuntimeError) as exc:
                    print(f"Photo {sequence} failed: {type(exc).__name__}", flush=True)
                    failures.append({"sequence": sequence, "error": type(exc).__name__})
                    counts["failed"] += 1
                else:
                    files[relative] = {"category": "image", "sha256": checksum}
                    derivatives.append({"sequence": sequence, "path": relative,
                                        "source_sha256": frame["sha256"],
                                        "metadata": dict(width=width, height=height, boxes=boxes)})
                    counts["faces"] += sum(box["class"] == "face" for box in boxes)
                    counts["license_plates"] += sum(box["class"] == "license_plate" for box in boxes)
                    counts["processed"] += 1
            if detector:
                counts["device"] = detector.device
                counts["warning"] = detector.warning
            counts["elapsed_seconds"] = round(time.monotonic() - started, 2)
            counts["remaining"] = len(frames) - index
            counts["eta_seconds"] = round(counts["elapsed_seconds"] * counts["remaining"] / index, 2)
            if progress_file:
                target = Path(progress_file)
                temporary = target.with_suffix(".tmp")
                temporary.write_text(str(round(index * 94 / len(frames))), encoding="ascii")
                temporary.replace(target)
                temporary = target.with_suffix(".json.tmp")
                write(temporary, counts)
                temporary.replace(target.with_suffix(".json"))
        warnings = [counts["warning"]] if counts.get("warning") else []
        if failures:
            warnings.append(f"{len(failures)} photos failed. See the processing manifest.")
        write(output / "privacy-manifest.json", {"schema": 1, "settings": config, "model": model,
                                                 "failures": failures})
        files["privacy-manifest.json"] = {"category": "report", "sha256": sha256(output / "privacy-manifest.json")}
        write(output / "result.json", {"contract": "streetview-module-output/v1", "status": "completed",
              "module": execution["module"], "version": execution["version"], "execution": execution["execution"],
              "files": files, "layers": [], "statistics": counts, "derivatives": derivatives, "warnings": warnings})
        return counts
    finally:
        if detector:
            detector.close()


if __name__ == "__main__":
    source, output, descriptor = map(Path, sys.argv[1:])
    try:
        process(source, output, json.loads(descriptor.read_text(encoding="utf-8")))
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr, flush=True)
        raise SystemExit(1) from exc

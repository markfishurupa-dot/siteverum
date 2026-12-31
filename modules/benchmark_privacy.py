"""Benchmark local Privacy Protection inference against optional pixel-box labels."""
import argparse
import json
import sys
import time
from pathlib import Path

MODULE = Path(__file__).resolve().parent / "privacy-protection"
sys.path[:0] = [str(MODULE), str(MODULE.parent.parent / "services")]

from privacy_detector import MeridianDetector
from privacy_images import CLASSES, PRESETS, iou, open_photo, settings, sha256

MANIFEST = json.loads((MODULE / "manifest.yaml").read_text(encoding="utf-8"))


def benchmark(model, photos, preset, device, labels):
    config = {key: rule["default"] for key, rule in MANIFEST["parameters"].items()}
    detector = MeridianDetector(model, settings(dict(config, preset=preset, device=device)))
    counts = {name: dict(detected=0, correct=0, labelled=0) for name in CLASSES}
    labelled_photos = 0
    started = time.perf_counter()
    try:
        for path in photos:
            with open_photo(path) as photo:
                detections = detector.detect(photo)
            expected = labels.get(path.name)
            labelled_photos += expected is not None
            for name, count in counts.items():
                predicted = [box["bbox"] for box in detections if box["class"] == name]
                count["detected"] += len(predicted)
                if expected is None:
                    continue
                count["labelled_predictions"] = count.get("labelled_predictions", 0) + len(predicted)
                remaining = [box["bbox"] for box in expected if box["class"] == name]
                count["labelled"] += len(remaining)
                for box in predicted:
                    best = max(range(len(remaining)), key=lambda i: iou(box, remaining[i]), default=None)
                    if best is not None and iou(box, remaining[best]) >= 0.5:
                        count["correct"] += 1
                        remaining.pop(best)
        elapsed = time.perf_counter() - started
        for count in counts.values():
            count["recall"] = count["correct"] / count["labelled"] if count["labelled"] else None
            predicted = count.get("labelled_predictions", 0)
            count["precision"] = count["correct"] / predicted if predicted else None
        return dict(preset=preset, photos=len(photos), labelled_photos=labelled_photos,
                    device=detector.device, warning=detector.warning, seconds=round(elapsed, 3),
                    photos_per_minute=round(60 * len(photos) / elapsed, 2), classes=counts)
    finally:
        detector.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("photos", type=Path, nargs="+")
    parser.add_argument("--preset", choices=PRESETS, action="append")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="cpu")
    parser.add_argument("--labels", type=Path, help="JSON keyed by filename with class and bbox objects")
    args = parser.parse_args()
    if sha256(args.model) != MANIFEST["model"]["sha256"]:
        parser.error("Model failed pinned SHA-256 verification")
    labels = json.loads(args.labels.read_text(encoding="utf-8")) if args.labels else {}
    for preset in args.preset or PRESETS:
        print(json.dumps(benchmark(args.model, args.photos, preset, args.device, labels)))

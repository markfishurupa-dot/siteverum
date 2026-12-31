import importlib.util
import json
from pathlib import Path
import sys

import pytest

Image = pytest.importorskip("PIL.Image")
ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "modules/privacy-protection"
sys.path[:0] = [str(ROOT / "services"), str(MODULE)]

from privacy_images import clip, open_photo, render, save_jpeg, settings, sha256
from module_processing import privacy

MANIFEST = json.loads((MODULE / "manifest.yaml").read_text(encoding="utf-8"))
CONFIG = {key: spec["default"] for key, spec in MANIFEST["parameters"].items()}


@pytest.mark.parametrize("method", ["gaussian", "pixelate", "solid"])
def test_render_never_changes_pixels_outside_effective_mask(method):
    photo = Image.new("RGB", (32, 24), "white")
    photo.paste("black", (4, 4, 6, 9))
    output = render(photo, [{"class": "face", "bbox": [0, 0, 12, 10]}],
                    settings(dict(CONFIG, method=method)))
    assert output.getpixel((4, 4)) != photo.getpixel((4, 4)) or method == "solid"
    assert output.getpixel((0, 0)) != photo.getpixel((0, 0))
    assert output.crop((15, 0, 32, 24)).tobytes() == photo.crop((15, 0, 32, 24)).tobytes()


def test_pixel_clipping_and_invalid_boxes():
    assert clip((-2, 5, 9, 12), 8, 11, .2) == (0, 4, 8, 11)
    for invalid in ((0, 0, float("inf"), 2), (5, 0, 2, 2), (0, 0, 1)):
        with pytest.raises(ValueError):
            clip(invalid, 10, 10)


def test_exif_orientation_and_metadata(tmp_path):
    photo = Image.new("RGB", (80, 40), "white")
    exif = photo.getexif()
    exif[274] = 6
    exif[315] = "private"
    source, output = tmp_path / "source.jpg", tmp_path / "output.jpg"
    photo.save(source, exif=exif)
    before = sha256(source)
    with open_photo(source) as upright:
        assert upright.size == (40, 80)
        assert save_jpeg(render(upright, [], settings(CONFIG)), output) == sha256(output)
    with Image.open(output) as protected:
        assert protected.size == (40, 80)
        assert not protected.getexif()
    assert sha256(source) == before


def test_small_and_overlapping_masks():
    photo = Image.new("RGB", (12, 12), "white")
    boxes = [{"class": "license_plate", "bbox": [10, 10, 12, 12]},
             {"class": "face", "bbox": [9, 9, 11, 11]}]
    out = render(photo, boxes, settings(CONFIG))
    assert out.getpixel((11, 11)) == (0, 0, 0)
    assert out.getpixel((0, 0)) == (255, 255, 255)


def test_presets_validate_and_tile_only_with_reasonable_overlap():
    from fastapi import HTTPException

    assert settings(CONFIG)["tile_size"] == 960
    assert settings(dict(CONFIG, preset="fast"))["tile_size"] == 0
    assert settings(dict(CONFIG, preset="high_privacy"))["plate_confidence"] < settings(CONFIG)["plate_confidence"]
    for config in (dict(CONFIG, tile_size=640, tile_overlap=400), dict(CONFIG, faces=False, plates=False)):
        with pytest.raises(HTTPException) as error:
            privacy.validate_config(config)
        assert error.value.status_code == 422


def test_manual_corrections_outlive_automatic_matching():
    edited = {"id": "manual", "class": "face", "bbox": [10, 10, 30, 30]}
    displaced = {"class": "face", "bbox": [9, 9, 30, 30]}
    adjacent = {"class": "face", "bbox": [32, 11, 42, 30]}
    row = {"automatic": [displaced, adjacent], "manual": [edited], "suppressed": [edited]}
    assert privacy.masks(row) == [adjacent, edited]


def test_tiles_and_class_aware_merge():
    pytest.importorskip("onnxruntime")
    import numpy as np
    from privacy_detector import decode, merge, windows

    window = (640, 0, 1280, 640)
    assert tuple(windows(1280, 640, 640, 0))[-1] == window
    boxes = np.array([[.5, .5, .25, .25]], dtype=np.float32)
    decoded = decode(boxes, np.array([[3, 2]]), window, (1280, 640), {"face": .3, "license_plate": .4})
    assert decoded[0]["bbox"] == [880, 240, 1040, 400]
    assert len(merge(decoded * 2)) == 2


def test_entrypoint_retains_success_when_a_photo_is_corrupt(tmp_path):
    pytest.importorskip("onnxruntime")

    spec = importlib.util.spec_from_file_location("privacy_entrypoint", MODULE / "main.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)

    class Detector:
        warning = None
        device = "cpu"

        def __init__(self, *_):
            pass

        def detect(self, _):
            return []

        def close(self):
            pass

    source, output = tmp_path / "input", tmp_path / "output"
    (source / "images").mkdir(parents=True)
    output.mkdir()
    frames = []
    for sequence in range(2):
        location = f"images/{sequence:06d}.jpg"
        path = source / location
        if sequence:
            path.write_bytes(b"not an image")
        else:
            Image.new("RGB", (64, 32), "white").save(path)
        frames.append(dict(sequence=sequence, image_path=location, sha256=sha256(path)))
    (source / "manifest.json").write_text(json.dumps({"frames": frames}), encoding="utf-8")
    execution = dict(model=MANIFEST["model"], parameters=CONFIG, module="privacy-protection", version="1.0.0",
                     execution="test")
    counts = entry.process(source, output, execution, Detector)
    assert (counts["processed"], counts["failed"], counts["faces"]) == (1, 1, 0)
    report = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert len(report["derivatives"]) == 1 and report["derivatives"][0]["sequence"] == 0
    assert report["files"]["images/000000.jpg"]["sha256"] == sha256(output / "images/000000.jpg")

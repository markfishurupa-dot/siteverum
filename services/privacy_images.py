"""Rendering and pixel geometry shared by the privacy module and reviewer."""
import hashlib
import math
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

MODULE = "privacy-protection"
CLASSES = ("face", "license_plate")
PRESETS = {
    "fast": (0, 0, 0.30, 0.30, 0.20, 0.20, 0.85),
    "balanced": (960, 160, 0.23, 0.23, 0.35, 0.20, 0.85),
    "high_privacy": (800, 240, 0.16, 0.16, 0.50, 0.35, 1.0),
}
MAX_PIXELS = 40_000_000


def settings(config):
    tile, overlap, face_conf, plate_conf, face_pad, plate_pad, strength = PRESETS[config["preset"]]
    defaults = dict(tile_size=tile, tile_overlap=overlap, face_confidence=face_conf,
                    plate_confidence=plate_conf, face_padding=face_pad, plate_padding=plate_pad,
                    strength=strength)
    return {**config, **{key: config[key] if config.get(key, -1) >= 0 else value
                         for key, value in defaults.items()}}


def open_photo(path):
    with Image.open(path) as source:
        if source.format not in ("JPEG", "PNG") or source.width * source.height > MAX_PIXELS:
            raise ValueError("Unsupported photo format or size")
        photo = ImageOps.exif_transpose(source).convert("RGB")
        photo.info.clear()
    return photo


def clip(box, width, height, padding=0):
    if len(box) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) for v in box):
        raise ValueError("Invalid pixel coordinates")
    x, y, right, bottom = box
    if x >= right or y >= bottom:
        raise ValueError("Empty pixel region")
    dx, dy = (right - x) * padding / 2, (bottom - y) * padding / 2
    return (max(0, math.floor(x - dx)), max(0, math.floor(y - dy)),
            min(width, math.ceil(right + dx)), min(height, math.ceil(bottom + dy)))


def iou(a, b):
    common = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    union = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - common
    return common / union if union else 0


def render(photo, boxes, config):
    output = photo.copy()
    strength = config["strength"]
    for mask in boxes:
        padding = config["face_padding" if mask["class"] == "face" else "plate_padding"]
        region = clip(mask["bbox"], *photo.size, padding)
        x, y, right, bottom = region
        if right <= x or bottom <= y:
            continue
        crop = output.crop(region)
        if config["method"] == "solid" or min(crop.size) <= 6:
            crop.paste((0, 0, 0), (0, 0, *crop.size))
        elif config["method"] == "pixelate":
            block = max(4, round(min(crop.size) * (0.25 + strength * 0.65)))
            small = tuple(max(1, side // block) for side in crop.size)
            crop = crop.resize(small, Image.Resampling.BOX).resize(crop.size, Image.Resampling.NEAREST)
        else:
            radius = max(4, max(crop.size) * (0.22 + strength * 0.36))
            crop = crop.filter(ImageFilter.GaussianBlur(radius))
        output.paste(crop, (x, y))
    return output


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save_jpeg(photo, destination):
    destination.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".jpg", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            photo.save(stream, format="JPEG", quality=92, subsampling=0, optimize=True)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        with Image.open(temporary) as saved:
            saved.load()
            if saved.format != "JPEG" or saved.size != photo.size:
                raise ValueError("Protected JPEG verification failed")
        checksum = sha256(temporary)
        temporary.replace(destination)
        return checksum
    finally:
        temporary.unlink(missing_ok=True)

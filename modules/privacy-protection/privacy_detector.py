"""Local Meridian Blur 1 ONNX adapter."""
import math

import numpy as np
import onnxruntime as ort
from PIL import Image

from privacy_images import CLASSES, clip, iou

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
CUDA = "CUDAExecutionProvider"
CPU = "CPUExecutionProvider"


def windows(width, height, tile, overlap):
    yield (0, 0, width, height)
    if not tile or max(width, height) <= tile:
        return

    def starts(length):
        edge = max(0, length - tile)
        return [*range(0, edge, tile - overlap), edge]

    for y in starts(height):
        for x in starts(width):
            yield (x, y, min(x + tile, width), min(y + tile, height))


def decode(boxes, logits, window, size, thresholds):
    x, y, right, bottom = window
    width, height = right - x, bottom - y
    scores = 1 / (1 + np.exp(-np.clip(logits[:, :2], -60, 60)))
    found = []
    for index, name in enumerate(CLASSES):
        if name not in thresholds:
            continue
        for row in np.flatnonzero(scores[:, index] >= thresholds[name]):
            cx, cy, w, h = map(float, boxes[row])
            if not all(map(math.isfinite, (cx, cy, w, h))) or min(w, h) <= 0:
                continue
            coordinates = clip((x + (cx - w/2)*width, y + (cy - h/2)*height,
                                x + (cx + w/2)*width, y + (cy + h/2)*height), *size)
            coordinates = (max(x, coordinates[0]), max(y, coordinates[1]),
                           min(right, coordinates[2]), min(bottom, coordinates[3]))
            if coordinates[0] < coordinates[2] and coordinates[1] < coordinates[3]:
                found.append({"class": name, "bbox": list(coordinates),
                              "confidence": float(scores[row, index])})
    return found


def merge(detections):
    kept = {name: [] for name in CLASSES}
    for item in sorted(detections, key=lambda detection: -detection["confidence"]):
        peers = kept[item["class"]]
        if all(iou(item["bbox"], other["bbox"]) < 0.45 for other in peers):
            peers.append(item)
    return [item for peers in kept.values() for item in peers]


class MeridianDetector:
    def __init__(self, path, config, gpu=True):
        self.path = path
        self.config = config
        self.warning = None
        self.options = ort.SessionOptions()
        self.options.intra_op_num_threads = config["cpu_threads"]
        self.options.inter_op_num_threads = 1
        requested = config["device"]
        if requested != "cpu" and gpu and CUDA in ort.get_available_providers():
            try:
                ort.preload_dlls()
                self.load(CUDA)
                return
            except Exception as error:
                self.warning = f"CUDA initialization failed ({type(error).__name__})"
        elif requested != "cpu":
            self.warning = "CUDA execution provider unavailable"
        if requested == "cuda":
            raise RuntimeError(self.warning)
        self.load(CPU)

    def load(self, provider):
        providers = [(CUDA, {"gpu_mem_limit": 4 * 1024**3}), CPU] if provider == CUDA else [CPU]
        self.session = ort.InferenceSession(str(self.path), sess_options=self.options, providers=providers)
        self.session.disable_fallback()
        if provider not in self.session.get_providers():
            raise RuntimeError(f"ONNX Runtime failed to initialize {provider}")
        self.device = "cuda" if provider == CUDA else "cpu"
        self.input = self.session.get_inputs()[0].name

    def infer(self, tensor):
        try:
            return self.session.run(["dets", "labels"], {self.input: tensor})
        except Exception:
            if self.device != "cuda" or self.config["device"] != "auto":
                raise
            self.warning = "CUDA inference failed. Remaining inference uses CPU."
            self.close()
            self.load(CPU)
            return self.session.run(["dets", "labels"], {self.input: tensor})

    def detect(self, photo):
        thresholds = {}
        if self.config["faces"]:
            thresholds["face"] = self.config["face_confidence"]
        if self.config["plates"]:
            thresholds["license_plate"] = self.config["plate_confidence"]
        found = []
        for window in windows(*photo.size, self.config["tile_size"], self.config["tile_overlap"]):
            crop = photo.crop(window).resize((640, 640), Image.Resampling.BILINEAR)
            pixels = np.asarray(crop, dtype=np.float32) / 255
            tensor = np.ascontiguousarray(((pixels - MEAN) / STD).transpose(2, 0, 1)[None])
            boxes, logits = self.infer(tensor)
            if not np.isfinite(boxes).all() or not np.isfinite(logits).all():
                raise ValueError("Nonfinite detector output")
            found.extend(decode(boxes[0], logits[0], window, photo.size, thresholds))
        return merge(found)

    def close(self):
        self.session = None

#!/usr/bin/env python3
"""Candidate 1: subject-aware sharpness.

The classical scorer measures edge energy across the WHOLE frame, which is its
known blind spot: a portrait with a soft, out-of-focus background scores low
even when the eyes are tack sharp, and a minimalist shot that is mostly empty
sky scores low while being perfectly in focus. A photographer does not judge
those frames as soft - they look at whether the SUBJECT is sharp.

This scorer does the same. It finds the subject with U^2-Net (a salient-object
model: it outputs a per-pixel map of where the subject is), then measures
Laplacian-variance sharpness INSIDE that region instead of across the frame. On
a bokeh portrait the subject region is just the sharp person, so the score
reflects the part that matters; the blurred background no longer drags it down.

The quality it reports is still a Laplacian variance, the same units and
direction as the classical scorer, so the two are directly comparable and a
single threshold rule works for both (ml/scorer.predictions_from_results). When
the subject model finds nothing confident - a flat landscape with no clear
subject - it falls back to the whole-frame score, so it never does worse than
classical on a frame it has no opinion about.

Needs requirements-ml.txt and the u2netp model (ml/download_models.py). CPU
only. No global state; the model loads once per scorer instance.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cull        # noqa: E402  loaders + Laplacian
import scoring     # noqa: E402
from ml.scorer import Scorer, ScoreResult          # noqa: E402
from ml.onnx_backend import OnnxModel               # noqa: E402

MODELS_DIR = Path(__file__).resolve().parent / "models"

# U^2-Net was trained on 320x320 inputs, normalised the way the original repo
# does: divide by 255, then subtract these per-channel means and divide by
# these stds (ImageNet-style, in RGB order).
U2NET_SIZE = 320
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

# A pixel is "subject" when its saliency is at least this share of the map's
# own maximum. Relative to the max, not absolute, because U^2-Net's output
# range varies with the image; a fraction of the peak is a stable cut.
SUBJECT_FRACTION = 0.5

# The subject mask must cover at least this share of the frame to be trusted.
# Below it, the model found almost nothing - a tiny speck is more likely noise
# than a subject - so the scorer falls back to the whole frame.
MIN_SUBJECT_AREA = 0.01


def _preprocess(image_bgr):
    """BGR image -> U^2-Net input tensor (1,3,320,320), normalised."""
    resized = cv2.resize(image_bgr, (U2NET_SIZE, U2NET_SIZE),
                         interpolation=cv2.INTER_AREA)
    rgb = resized[:, :, ::-1].astype(np.float32) / 255.0
    rgb = (rgb - _MEAN) / _STD
    chw = np.transpose(rgb, (2, 0, 1)).astype(np.float32)
    return chw[np.newaxis, ...]


def _saliency_map(model, image_bgr):
    """Run U^2-Net and return its main saliency map, 0-1, at 320x320.

    U^2-Net emits seven maps (deep supervision); the first is the fused,
    best one. It is min-max normalised to 0-1, the standard post-processing.
    """
    outputs = model.run_single(_preprocess(image_bgr))
    sal = outputs[0][0, 0]                       # (320, 320)
    lo, hi = float(sal.min()), float(sal.max())
    if hi - lo < 1e-8:
        return np.zeros_like(sal)
    return (sal - lo) / (hi - lo)


def subject_mask(saliency, shape):
    """Turn a 0-1 saliency map into a boolean subject mask at `shape` (h, w)."""
    h, w = shape
    resized = cv2.resize(saliency, (w, h), interpolation=cv2.INTER_LINEAR)
    peak = float(resized.max())
    if peak < 1e-6:
        return np.zeros((h, w), dtype=bool)
    return resized >= (SUBJECT_FRACTION * peak)


def sharpness_in_region(image_bgr, mask):
    """Laplacian variance computed over the masked pixels only.

    The frame is first normalised to the same 1000px long edge the classical
    scorer uses, so the two scores are in the same units and a single threshold
    serves both. The Laplacian is taken on the whole grey frame, then its
    variance is measured only where the mask is true - masking before the
    filter would invent edges at the mask boundary.
    """
    h, w = image_bgr.shape[:2]
    scale = cull.NORMALIZED_LONGEST_SIDE / max(h, w)
    if scale < 1:
        image_bgr = cv2.resize(
            image_bgr, (max(1, round(w * scale)), max(1, round(h * scale))),
            interpolation=cv2.INTER_AREA)
        mask = cv2.resize(mask.astype(np.uint8),
                          (image_bgr.shape[1], image_bgr.shape[0]),
                          interpolation=cv2.INTER_NEAREST).astype(bool)

    grey = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    lap = cv2.Laplacian(grey, cv2.CV_64F)
    values = lap[mask]
    if values.size < 2:
        return None
    return float(values.var())


class SubjectSharpnessScorer(Scorer):
    """Sharpness measured inside the detected subject, not across the frame."""

    name = "subject"

    def __init__(self, model_path=None):
        self.model = OnnxModel(model_path or (MODELS_DIR / "u2netp.onnx"))

    def score(self, source, photo_name=None) -> ScoreResult:
        start = time.perf_counter()
        ps = scoring.score_photo(source, name=photo_name)
        if not ps.ok:
            return ScoreResult(name=self.name, load_error=ps.load_error,
                               photo_score=ps,
                               elapsed_ms=(time.perf_counter() - start) * 1000)

        # Decode once more for the pixels. score_photo gave us the measurements
        # and the name; the saliency model needs the image itself.
        image = self._load(source)
        if image is None:
            # Could not get pixels for the subject model; fall back cleanly to
            # the classical whole-frame score rather than failing the photo.
            return ScoreResult(name=self.name, quality=ps.blur, photo_score=ps,
                               extra={"subject": False, "reason": "no pixels"},
                               elapsed_ms=(time.perf_counter() - start) * 1000)

        saliency = _saliency_map(self.model, image)
        mask = subject_mask(saliency, image.shape[:2])
        area = float(mask.mean())

        if area < MIN_SUBJECT_AREA:
            # No confident subject: behave exactly like classical, so the
            # scorer never loses to classical on a frame it cannot judge.
            quality = ps.blur
            extra = {"subject": False, "subject_area": round(area, 4),
                     "whole_frame_blur": round(ps.blur, 2)}
        else:
            subject_blur = sharpness_in_region(image, mask)
            if subject_blur is None:
                quality = ps.blur
                extra = {"subject": False, "subject_area": round(area, 4)}
            else:
                quality = subject_blur
                extra = {"subject": True, "subject_area": round(area, 4),
                         "subject_blur": round(subject_blur, 2),
                         "whole_frame_blur": round(ps.blur, 2)}

        return ScoreResult(
            name=self.name, quality=float(quality), photo_score=ps, extra=extra,
            elapsed_ms=(time.perf_counter() - start) * 1000)

    @staticmethod
    def _load(source):
        """Decode the source to BGR pixels, from a path or bytes."""
        try:
            if isinstance(source, (bytes, bytearray, memoryview)):
                array = np.frombuffer(bytes(source), dtype=np.uint8)
                return cv2.imdecode(array, cv2.IMREAD_COLOR)
            image, _ = cull.load_image(Path(source))
            return image
        except Exception:
            return None

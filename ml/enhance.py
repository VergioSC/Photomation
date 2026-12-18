#!/usr/bin/env python3
"""AI enhancement: generative restoration that ALTERS the photo's content.

This is different in kind from everything else in Photomation, and the
difference matters. The classical scorer and auto-adjust MEASURE a photo and
move sliders; they never invent anything. This runs Real-ESRGAN, a generative
super-resolution model that restores and INVENTS fine detail - it paints pixels
that were not in the frame. The project's README argued against exactly this
("fabrication, not editing"); adding it is a deliberate, documented reversal of
that principle (see docs/decisions/0005). Two things keep it honest:

  - Non-destructive: the original is never touched. Enhancement writes a NEW
    file; the input is only read.
  - Honestly labelled: wherever it appears it is called "AI enhance
    (generative - alters content)", never confused with the measurement-based
    auto-adjust.

It runs on CPU and is slow (seconds per photo; a large region can take tens of
seconds), so it is on-demand, one photo at a time - never an automatic pass
over a shoot.

Needs requirements-ml.txt and the realesr-general-x4v3 model
(ml/download_models.py). No global state; the model loads once per Enhancer.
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

from ml.onnx_backend import OnnxModel     # noqa: E402

MODELS_DIR = Path(__file__).resolve().parent / "models"
MODEL_FILE = "realesr-general-x4v3.onnx"

# The model upscales 4x. Enhancement is done in tiles so a large photo does not
# need the whole 4x output in memory at once, and so each ONNX call stays a
# bounded, predictable cost. Tiles overlap by a margin that is cropped off after
# upscaling, so seams between tiles do not show.
NATIVE_SCALE = 4
TILE = 256          # input tile side, in pixels
OVERLAP = 16        # input overlap, trimmed from the 4x output


class EnhanceError(Exception):
    """Raised when enhancement cannot run (no model, bad image)."""


class Enhancer:
    """Real-ESRGAN restorer. Enhances one image into a new, larger one.

    `scale` is the final multiple applied to the input's longest side. The
    model is a 4x upscaler; a smaller requested scale is reached by downscaling
    the 4x result, so 2x and "same size, cleaned up" are both available without
    a second model.
    """

    name = "realesr-general-x4v3"

    def __init__(self, model_path=None):
        self.model = OnnxModel(model_path or (MODELS_DIR / MODEL_FILE))

    def enhance_array(self, image_bgr, scale=2):
        """Enhance a BGR uint8 image. Returns a BGR uint8 image. Never in place.

        Tiled 4x inference, then resized to the requested `scale`. The input is
        not modified.
        """
        if image_bgr is None or image_bgr.size == 0:
            raise EnhanceError("empty image")
        h, w = image_bgr.shape[:2]
        up = self._run_tiled(image_bgr)                 # 4x
        if scale != NATIVE_SCALE:
            target = (max(1, round(w * scale)), max(1, round(h * scale)))
            interp = cv2.INTER_AREA if scale < NATIVE_SCALE else cv2.INTER_CUBIC
            up = cv2.resize(up, target, interpolation=interp)
        return up

    def _run_tiled(self, image_bgr):
        """Upscale 4x, tile by tile, writing into one output canvas."""
        h, w = image_bgr.shape[:2]
        out = np.zeros((h * NATIVE_SCALE, w * NATIVE_SCALE, 3), dtype=np.uint8)
        name = self.model.input_name()

        for y in range(0, h, TILE):
            for x in range(0, w, TILE):
                # Input tile, grown by the overlap on every side, then clamped.
                x0, y0 = max(0, x - OVERLAP), max(0, y - OVERLAP)
                x1, y1 = min(w, x + TILE + OVERLAP), min(h, y + TILE + OVERLAP)
                tile = image_bgr[y0:y1, x0:x1]

                inp = (tile[:, :, ::-1].astype(np.float32) / 255.0)
                inp = np.transpose(inp, (2, 0, 1))[np.newaxis, ...]
                result = self.model.run({name: inp})[0][0]
                result = np.clip(result, 0.0, 1.0)
                result = np.transpose(result, (1, 2, 0))[:, :, ::-1] * 255.0
                result = result.astype(np.uint8)

                # Map the un-overlapped core of this tile back into the canvas.
                cx0, cy0 = (x - x0) * NATIVE_SCALE, (y - y0) * NATIVE_SCALE
                cw = min(TILE, w - x) * NATIVE_SCALE
                ch = min(TILE, h - y) * NATIVE_SCALE
                core = result[cy0:cy0 + ch, cx0:cx0 + cw]
                out[y * NATIVE_SCALE:y * NATIVE_SCALE + ch,
                    x * NATIVE_SCALE:x * NATIVE_SCALE + cw] = core
        return out

    def enhance_file(self, source, target, scale=2, max_input_side=1200):
        """Read `source`, enhance, write a NEW file at `target`. Never edits source.

        `max_input_side` caps the input's long edge before enhancing: the cost
        and memory of 4x inference grow with the input area, and feeding a full
        24MP frame in would take minutes and gigabytes. Capping the input keeps
        a single enhance to seconds while still producing a larger, restored
        result. Returns (elapsed_ms, out_size).
        """
        import cull
        try:
            image, _ = cull.load_image(Path(source), reduced=False)
        except Exception as exc:
            raise EnhanceError(f"could not read {source}: {exc}") from exc

        h, w = image.shape[:2]
        longest = max(h, w)
        if longest > max_input_side:
            s = max_input_side / longest
            image = cv2.resize(image, (round(w * s), round(h * s)),
                               interpolation=cv2.INTER_AREA)

        start = time.perf_counter()
        out = self.enhance_array(image, scale=scale)
        elapsed_ms = (time.perf_counter() - start) * 1000

        Path(target).parent.mkdir(parents=True, exist_ok=True)
        # Save as JPEG, full chroma, so the restored detail is not re-softened by
        # subsampling. The original file is untouched - this is a new path.
        ok = cv2.imwrite(str(target), out, [cv2.IMWRITE_JPEG_QUALITY, 95,
                                             cv2.IMWRITE_JPEG_SAMPLING_FACTOR,
                                             cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444])
        if not ok:
            raise EnhanceError(f"could not write {target}")
        return elapsed_ms, (out.shape[1], out.shape[0])


def available(model_path=None):
    """True when the enhancer can run: onnxruntime installed and model present."""
    try:
        import onnxruntime     # noqa: F401
    except ImportError:
        return False
    path = Path(model_path or (MODELS_DIR / MODEL_FILE))
    return path.is_file()

#!/usr/bin/env python3
"""The ONNX Runtime plumbing every ML scorer sits on.

One job: load an .onnx model once, on CPU, and run it. ONNX Runtime (CPU), not
torch, on purpose - the CPU runtime is ~20-50MB against 800MB+ for a torch
stack, which is what a Phase 3 Fargate/Lambda image and its cold start have to
carry. Verified to run on Python 3.14 (see ADR 0003).

A model is loaded lazily, on first use, so importing a scorer costs nothing and
needs no model file - the tests and the harness can construct a scorer, and
only a real scoring call touches the weights. That mirrors how storage_s3 makes
its boto3 client lazily, for the same reason.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import numpy as np


class OnnxModel:
    """A lazily loaded ONNX Runtime session, CPU only.

    Records load time and reports the input/output names and shapes, which the
    experiment writes down per model (file size, load time, latency) as the
    brief asks.
    """

    def __init__(self, model_path, providers=None):
        self.model_path = Path(model_path)
        # CPU only. The experiment is a fair CPU-to-CPU comparison and the
        # deployment target is a small CPU container; a GPU provider would make
        # the numbers depend on whatever hardware happened to run them.
        self.providers = providers or ["CPUExecutionProvider"]
        self._session = None
        self.load_ms = 0.0

    @property
    def session(self):
        if self._session is None:
            import onnxruntime as ort
            if not self.model_path.is_file():
                raise FileNotFoundError(
                    f"model not found: {self.model_path}. Run "
                    f"ml/download_models.py to fetch it (weights are not "
                    f"committed to the repo).")
            start = time.perf_counter()
            options = ort.SessionOptions()
            # Deterministic, single-threaded by default: the per-photo latency
            # the experiment reports should not depend on how many cores the
            # measuring machine happened to have. A deployment can raise this.
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            self._session = ort.InferenceSession(
                str(self.model_path), sess_options=options,
                providers=self.providers)
            self.load_ms = (time.perf_counter() - start) * 1000
        return self._session

    @property
    def file_size_bytes(self) -> int:
        return self.model_path.stat().st_size if self.model_path.is_file() else 0

    def input_name(self) -> str:
        return self.session.get_inputs()[0].name

    def input_shape(self):
        return self.session.get_inputs()[0].shape

    def run(self, feed: dict):
        """Run inference. `feed` maps input name -> numpy array. Returns outputs."""
        return self.session.run(None, feed)

    def run_single(self, array: np.ndarray):
        """Run the model on one already-prepared input array."""
        return self.run({self.input_name(): array})


def letterbox_bgr(image, size):
    """Resize a BGR image to a square `size` x `size`, preserving aspect.

    Pads with grey rather than stretching, because stretching a portrait into a
    square distorts exactly the subject proportions a quality or saliency model
    is reading. Returns a float32 array still in BGR, HxWx3, 0-255.
    """
    import cv2
    h, w = image.shape[:2]
    scale = size / max(h, w)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    resized = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_AREA)
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)   # neutral grey pad
    top, left = (size - nh) // 2, (size - nw) // 2
    canvas[top:top + nh, left:left + nw] = resized
    return canvas.astype(np.float32)


def to_nchw_rgb(image_bgr_float, mean=None, std=None):
    """BGR HxWx3 (0-255 float) -> NCHW RGB (1,3,H,W), optionally normalised.

    Most ImageNet-trained models want RGB, channels-first, normalised by a mean
    and standard deviation. Defaults leave the values in 0-1 with no per-channel
    normalisation; pass mean/std for a model that needs it.
    """
    rgb = image_bgr_float[:, :, ::-1] / 255.0
    if mean is not None:
        rgb = (rgb - np.asarray(mean, dtype=np.float32)) / np.asarray(std, dtype=np.float32)
    chw = np.transpose(rgb, (2, 0, 1)).astype(np.float32)
    return chw[np.newaxis, ...]

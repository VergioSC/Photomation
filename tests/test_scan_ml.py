#!/usr/bin/env python3
"""Checks for the opt-in ML score on /api/scan.

The default scan must be unchanged (classical only); ?ml=subject must add an
ml_score alongside the classical score without replacing it. The ML path needs
onnxruntime and the u2netp model, so those assertions SKIP cleanly when either
is absent (CI does not download weights).
Run: .venv/bin/python tests/test_scan_ml.py"""

import importlib
import json
import os
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MODEL_PATH = ROOT / "ml" / "models" / "u2netp.onnx"


def _model_available():
    try:
        import onnxruntime     # noqa: F401
    except ImportError:
        return False
    return MODEL_PATH.is_file()


def _client(folder):
    os.environ["PHOTOMATION_KEEP_BATCH"] = "1"
    os.environ["PHOTOMATION_PASSWORD"] = ""
    os.environ["PHOTOMATION_INPUT"] = str(folder)
    import config
    importlib.reload(config)
    import app as app_module
    importlib.reload(app_module)
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def _events(raw):
    out = []
    for line in raw.splitlines():
        line = line.strip()
        if line.startswith("data: "):
            out.append(json.loads(line[len("data: "):]))
    return out


def _make_photos(folder):
    # A bokeh-style frame (sharp centre on a blurred background) and a flat one.
    rng = np.random.default_rng(3)
    bg = cv2.GaussianBlur(
        cv2.resize(rng.integers(0, 255, (20, 20, 3), dtype=np.uint8),
                   (900, 900), interpolation=cv2.INTER_CUBIC), (0, 0), 14)
    img = bg.copy()
    img[310:590, 310:590] = rng.integers(0, 255, (280, 280, 3), dtype=np.uint8)
    cv2.imwrite(str(Path(folder) / "bokeh.jpg"), img)
    cv2.imwrite(str(Path(folder) / "flat.jpg"),
                np.full((600, 600, 3), 128, dtype=np.uint8))


def test_default_scan_has_no_ml_fields():
    """The ordinary scan must stay classical-only and fast, with the ML keys
    absent from every photo event."""
    with tempfile.TemporaryDirectory() as folder:
        _make_photos(folder)
        client = _client(folder)
        events = _events(client.get("/api/scan").get_data(as_text=True))
    photos = [e for e in events if e["type"] == "photo"]
    assert photos, "expected photo events"
    for p in photos:
        assert "ml_score" not in p, "default scan should not carry an ml_score"
    start = next(e for e in events if e["type"] == "start")
    assert start["ml"] is None


def test_ml_scan_adds_a_score_alongside_classical():
    if not _model_available():
        print("  SKIP  u2netp model or onnxruntime not available")
        return
    with tempfile.TemporaryDirectory() as folder:
        _make_photos(folder)
        client = _client(folder)
        events = _events(client.get("/api/scan?ml=subject").get_data(as_text=True))
    start = next(e for e in events if e["type"] == "start")
    assert start["ml"] == "subject" and start["ml_error"] is None
    photos = {e["name"]: e for e in events if e["type"] == "photo"}
    # Classical score is still present and unchanged in shape.
    for p in photos.values():
        assert "score" in p and "ml_score" in p, p
        assert "ml_subject" in p
    # The bokeh frame should have a subject; its ML score beats its classical.
    bokeh = photos["bokeh.jpg"]
    assert bokeh["ml_subject"] is True
    assert bokeh["ml_score"] > bokeh["score"], (bokeh["ml_score"], bokeh["score"])


def test_ml_scan_missing_model_falls_back_with_a_note(monkeypatch=None):
    """If ML is requested but the model is missing, the scan still completes on
    the classical score and reports the reason once in the start event."""
    with tempfile.TemporaryDirectory() as folder:
        _make_photos(folder)
        client = _client(folder)
        import app as app_module
        # Force the "model unavailable" branch regardless of local state.
        original = app_module._ml_scorer_for
        app_module._ml_scorer_for = lambda name: (None, "model missing") if name == "subject" else (None, None)
        try:
            events = _events(client.get("/api/scan?ml=subject").get_data(as_text=True))
        finally:
            app_module._ml_scorer_for = original
    start = next(e for e in events if e["type"] == "start")
    assert start["ml"] is None and start["ml_error"] == "model missing"
    photos = [e for e in events if e["type"] == "photo"]
    assert photos and all("ml_score" not in p for p in photos), \
        "a missing model must fall back to classical, not add ML fields"


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"  PASS  {name}")
        except AssertionError as exc:
            failures += 1
            print(f"  FAIL  {name}: {exc}")
    print(f"\n{failures} failure(s)")
    sys.exit(1 if failures else 0)

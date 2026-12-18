#!/usr/bin/env python3
"""Checks for AI enhancement: it must be non-destructive and honestly handled.

The core guarantee - the original is never modified - is tested with the real
model when it is present, and SKIPPED cleanly when it is not (CI does not
download weights). The route-shape and availability checks run without a model.
Run: .venv/bin/python tests/test_enhance.py"""

import hashlib
import importlib
import os
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MODEL_PATH = ROOT / "ml" / "models" / "realesr-general-x4v3.onnx"


def _model_available():
    try:
        import onnxruntime     # noqa: F401
    except ImportError:
        return False
    return MODEL_PATH.is_file()


def _app(folder):
    os.environ["PHOTOMATION_KEEP_BATCH"] = "1"
    os.environ["PHOTOMATION_PASSWORD"] = ""
    os.environ["PHOTOMATION_INPUT"] = str(Path(folder) / "input")
    os.environ["PHOTOMATION_OUTPUT"] = str(Path(folder) / "output")
    import config
    importlib.reload(config)
    import app as app_module
    importlib.reload(app_module)
    app_module.app.config["TESTING"] = True
    return app_module


def _keeper(folder, name="shot.jpg"):
    keep = Path(folder) / "output" / "keep"
    keep.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(2)
    img = cv2.resize(rng.integers(0, 255, (60, 60, 3), dtype=np.uint8),
                     (700, 500), interpolation=cv2.INTER_CUBIC)
    path = keep / name
    cv2.imwrite(str(path), img)
    return path


def test_status_reports_availability_without_crashing():
    with tempfile.TemporaryDirectory() as folder:
        client = _app(folder).app.test_client()
        data = client.get("/api/enhance/status").get_json()
    assert "available" in data and isinstance(data["available"], bool)


def test_enhancing_a_missing_keeper_is_404():
    if not _model_available():
        print("  SKIP  realesr model or onnxruntime not available")
        return
    with tempfile.TemporaryDirectory() as folder:
        _keeper(folder)
        client = _app(folder).app.test_client()
        assert client.post("/api/enhance/nope.jpg").status_code == 404


def test_enhance_writes_a_new_file_and_never_touches_the_original():
    """The one guarantee that matters: the original's bytes are unchanged, and
    a new enhanced file appears under output/enhanced/."""
    if not _model_available():
        print("  SKIP  realesr model or onnxruntime not available")
        return
    with tempfile.TemporaryDirectory() as folder:
        src = _keeper(folder)
        before = hashlib.sha256(src.read_bytes()).hexdigest()
        client = _app(folder).app.test_client()

        reply = client.post("/api/enhance/shot.jpg?scale=2")
        assert reply.status_code == 200, reply.get_json()
        data = reply.get_json()
        assert data["kind"] == "ai-generative", "must be labelled generative"

        after = hashlib.sha256(src.read_bytes()).hexdigest()
        # Read the written path from the response, not by reconstructing it:
        # config resolves paths (symlinks, /tmp -> /private/tmp on macOS), so a
        # hand-built path can differ from where the file really landed.
        enhanced = Path(data["dir"]) / data["out"]
        assert before == after, "the original file was modified - must never happen"
        assert enhanced.is_file(), f"no enhanced file at {enhanced}"
    # The enhanced file is larger (2x) than a plain copy would be, i.e. it ran.
    assert data["width"] > 700 and data["height"] > 500, (data["width"], data["height"])


def test_enhance_without_the_library_is_a_clean_503():
    """If onnxruntime/model is absent, the route must say so, not 500."""
    with tempfile.TemporaryDirectory() as folder:
        _keeper(folder)
        app_module = _app(folder)
        # Force the "unavailable" branch regardless of local state.
        import ml.enhance as enhance_module
        original = enhance_module.available
        enhance_module.available = lambda *a, **k: False
        try:
            reply = app_module.app.test_client().post("/api/enhance/shot.jpg")
        finally:
            enhance_module.available = original
    assert reply.status_code == 503, reply.status_code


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

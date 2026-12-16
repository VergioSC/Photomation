#!/usr/bin/env python3
"""Checks for the Scorer interface and the ONNX plumbing.

The ONNX checks build a TINY synthetic model in a temp file - no weights are
downloaded, so CI needs no network and no real model. They prove the plumbing
(lazy load, CPU inference, letterbox, NCHW) runs end to end on this Python, and
that ClassicalScorer reproduces the Phase 0 numbers exactly.
Run: .venv/bin/python tests/test_scorer.py"""

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import scoring                              # noqa: E402
from ml.scorer import (Scorer, ScoreResult, ClassicalScorer,  # noqa: E402
                       predictions_from_results)


def scene(seed, size=600):
    rng = np.random.default_rng(seed)
    small = rng.integers(20, 235, (12, 16, 3), dtype=np.uint8)
    return cv2.GaussianBlur(
        cv2.resize(small, (size, size * 3 // 4), interpolation=cv2.INTER_CUBIC), (0, 0), 3)


def _write_jpeg(folder, name, image):
    path = Path(folder) / name
    cv2.imwrite(str(path), image)
    return path


# --------------------------------------------------- ClassicalScorer regression

def test_classical_scorer_reproduces_phase0_blur():
    """The classical scorer's quality IS the Phase 0 blur score, so the ML
    scorer has a fair, unchanged number to beat."""
    with tempfile.TemporaryDirectory() as folder:
        path = _write_jpeg(folder, "f.jpg", scene(1))
        want = scoring.score_photo(path).blur
        got = ClassicalScorer().score(path)
    assert got.ok
    assert got.name == "classical"
    assert got.quality == want, (got.quality, want)
    assert got.photo_score is not None and got.photo_score.signature != 0


def test_classical_scorer_reports_a_bad_file_not_a_crash():
    with tempfile.TemporaryDirectory() as folder:
        bad = Path(folder) / "broken.jpg"
        bad.write_bytes(b"not a jpeg")
        got = ClassicalScorer().score(bad)
    assert not got.ok and got.load_error


def test_predictions_from_results_matches_the_threshold_rule():
    """keep when quality >= threshold; a failed photo is a cull."""
    results = [
        ScoreResult(name="classical", quality=150.0,
                    photo_score=scoring.PhotoScore(name="a.jpg", blur=150.0)),
        ScoreResult(name="classical", quality=50.0,
                    photo_score=scoring.PhotoScore(name="b.jpg", blur=50.0)),
        ScoreResult(name="classical", load_error="x",
                    photo_score=scoring.PhotoScore(name="c.jpg", load_error="x")),
    ]
    preds = predictions_from_results(results, threshold=100)
    assert preds == {"a.jpg": "keep", "b.jpg": "cull", "c.jpg": "cull"}, preds


def test_the_interface_requires_score():
    class Empty(Scorer):
        pass
    try:
        Empty().score("x")
    except NotImplementedError:
        return
    assert False, "a Scorer subclass that does not implement score should raise"


# ------------------------------------------------------------- ONNX plumbing

def _build_tiny_model(path):
    """A minimal ONNX model: global-average-pool a 1x3xHxW input to 1x3.

    Small enough to build in-memory, real enough to prove a session runs. If
    onnx/onnxruntime are not installed, the caller skips.
    """
    import onnx
    from onnx import helper, TensorProto
    x = helper.make_tensor_value_info("input", TensorProto.FLOAT, [1, 3, None, None])
    y = helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, 3, 1, 1])
    node = helper.make_node("GlobalAveragePool", ["input"], ["output"])
    graph = helper.make_graph([node], "tiny", [x], [y])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    onnx.save(model, str(path))


def _onnx_available():
    try:
        import onnx            # noqa: F401
        import onnxruntime     # noqa: F401
        return True
    except ImportError:
        return False


def test_onnx_model_loads_lazily_and_runs_on_cpu():
    if not _onnx_available():
        print("  SKIP  onnx/onnxruntime not installed")
        return
    from ml.onnx_backend import OnnxModel, letterbox_bgr, to_nchw_rgb
    with tempfile.TemporaryDirectory() as folder:
        model_path = Path(folder) / "tiny.onnx"
        _build_tiny_model(model_path)

        model = OnnxModel(model_path)
        # Lazy: no session until first use.
        assert model._session is None, "model loaded before it was used"
        assert model.file_size_bytes > 0

        image = scene(2)
        prepared = to_nchw_rgb(letterbox_bgr(image, 64))
        assert prepared.shape == (1, 3, 64, 64), prepared.shape
        out = model.run_single(prepared)
        assert out[0].shape == (1, 3, 1, 1), out[0].shape
        assert model._session is not None and model.load_ms >= 0


def test_onnx_model_reports_a_missing_file_clearly():
    if not _onnx_available():
        print("  SKIP  onnx/onnxruntime not installed")
        return
    from ml.onnx_backend import OnnxModel
    model = OnnxModel(Path("/does/not/exist.onnx"))
    try:
        _ = model.session
    except FileNotFoundError as exc:
        assert "download_models" in str(exc)
        return
    assert False, "a missing model file should raise FileNotFoundError"


def test_letterbox_preserves_aspect_with_grey_padding():
    if not _onnx_available():
        print("  SKIP  onnx/onnxruntime not installed")
        return
    from ml.onnx_backend import letterbox_bgr
    # A wide image: 300x100. Letterboxed to 128 it should keep the content
    # band and pad the rest with neutral grey (114), not stretch.
    wide = np.full((100, 300, 3), 200, dtype=np.uint8)
    out = letterbox_bgr(wide, 128)
    assert out.shape == (128, 128, 3)
    # Top and bottom rows are padding (the content is a centred band).
    assert abs(out[0, 64, 0] - 114) < 1, "padding should be neutral grey"
    assert abs(out[64, 64, 0] - 200) < 1, "centre should hold the content"


def test_ml_scorer_builds_on_the_onnx_model():
    """An MLScorer wired to the tiny model produces a ScoreResult through the
    same interface - proving a candidate can be built on this plumbing."""
    if not _onnx_available():
        print("  SKIP  onnx/onnxruntime not installed")
        return
    from ml.onnx_backend import OnnxModel, letterbox_bgr, to_nchw_rgb

    class DemoScorer(Scorer):
        name = "demo"
        def __init__(self, model_path):
            self.model = OnnxModel(model_path)
        def score(self, source, photo_name=None):
            ps = scoring.score_photo(source, name=photo_name)
            if not ps.ok:
                return ScoreResult(name=self.name, load_error=ps.load_error,
                                   photo_score=ps)
            import cull
            img, _ = cull.load_image(Path(source))
            out = self.model.run_single(to_nchw_rgb(letterbox_bgr(img, 64)))
            # Use the pooled green channel as a stand-in "quality".
            quality = float(out[0][0, 1, 0, 0])
            return ScoreResult(name=self.name, quality=quality, photo_score=ps,
                               elapsed_ms=ps.elapsed_ms)

    with tempfile.TemporaryDirectory() as folder:
        model_path = Path(folder) / "tiny.onnx"
        _build_tiny_model(model_path)
        img_path = _write_jpeg(folder, "f.jpg", scene(3))
        result = DemoScorer(model_path).score(img_path, photo_name="f.jpg")
    assert result.ok and result.name == "demo"
    assert result.photo_score is not None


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

#!/usr/bin/env python3
"""Checks for the subject-aware sharpness scorer.

The pure pieces - how a saliency map becomes a mask, and how sharpness is
measured inside a region - are tested with hand-made arrays and no model, so
they run in CI without downloading weights. The full-scorer checks need the
real u2netp model and onnxruntime, so they SKIP cleanly when either is absent
(CI does not download weights; run them locally after ml/download_models.py).
Run: .venv/bin/python tests/test_subject_sharpness.py"""

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MODEL_PATH = ROOT / "ml" / "models" / "u2netp.onnx"


def _ml_available():
    try:
        import onnxruntime     # noqa: F401
        return True
    except ImportError:
        return False


def _model_available():
    return _ml_available() and MODEL_PATH.is_file()


# --------------------------------------------------- pure helpers (no model)

def test_subject_mask_picks_the_salient_region():
    from ml.subject_sharpness import subject_mask
    # A saliency map that is hot in the centre, cold elsewhere.
    sal = np.zeros((32, 32), dtype=np.float32)
    sal[12:20, 12:20] = 1.0
    mask = subject_mask(sal, (64, 64))             # upscaled to the frame size
    assert mask.shape == (64, 64)
    assert mask.any(), "a clear salient blob should produce a mask"
    assert not mask.all(), "the mask should not cover the whole frame"
    # The hot centre must be inside the mask; a far corner must not.
    assert mask[32, 32], "centre of the salient blob should be subject"
    assert not mask[0, 0], "a cold corner should not be subject"


def test_subject_mask_is_empty_for_a_flat_map():
    from ml.subject_sharpness import subject_mask
    flat = np.zeros((32, 32), dtype=np.float32)
    assert not subject_mask(flat, (64, 64)).any(), "no saliency -> no subject"


def test_sharpness_in_region_reads_only_the_masked_pixels():
    """A sharp subject on a flat background: measuring inside the subject must
    score far higher than measuring the flat background."""
    from ml.subject_sharpness import sharpness_in_region
    img = np.full((400, 400, 3), 128, dtype=np.uint8)      # flat grey
    # A high-detail square in the middle.
    rng = np.random.default_rng(0)
    img[150:250, 150:250] = rng.integers(0, 255, (100, 100, 3), dtype=np.uint8)

    subject = np.zeros((400, 400), dtype=bool)
    subject[150:250, 150:250] = True
    background = np.zeros((400, 400), dtype=bool)
    background[0:100, 0:100] = True

    sharp = sharpness_in_region(img, subject)
    flat = sharpness_in_region(img, background)
    assert sharp > flat * 10, (
        f"subject sharpness {sharp:.0f} should dwarf flat background {flat:.0f}")


def test_sharpness_in_region_handles_a_tiny_mask():
    from ml.subject_sharpness import sharpness_in_region
    img = np.full((100, 100, 3), 100, dtype=np.uint8)
    mask = np.zeros((100, 100), dtype=bool)
    mask[0, 0] = True                              # a single pixel: too few
    assert sharpness_in_region(img, mask) is None


def test_preprocess_makes_the_u2net_input_shape():
    from ml.subject_sharpness import _preprocess, U2NET_SIZE
    img = np.full((480, 640, 3), 100, dtype=np.uint8)
    tensor = _preprocess(img)
    assert tensor.shape == (1, 3, U2NET_SIZE, U2NET_SIZE), tensor.shape
    assert tensor.dtype == np.float32


# ------------------------------------------- full scorer (needs the model)

def test_scorer_beats_classical_on_a_bokeh_subject():
    """The reason this candidate exists: a sharp subject on a soft background.
    Subject-aware sharpness should not be dragged down by the blur, so it
    scores the subject higher than the whole-frame classical number."""
    if not _model_available():
        print("  SKIP  u2netp model or onnxruntime not available")
        return
    from ml.subject_sharpness import SubjectSharpnessScorer
    from ml.scorer import ClassicalScorer

    rng = np.random.default_rng(0)
    bg = cv2.GaussianBlur(
        cv2.resize(rng.integers(0, 255, (20, 20, 3), dtype=np.uint8),
                   (1000, 1000), interpolation=cv2.INTER_CUBIC), (0, 0), 15)
    img = bg.copy()
    img[350:650, 350:650] = rng.integers(0, 255, (300, 300, 3), dtype=np.uint8)

    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "bokeh.jpg"
        cv2.imwrite(str(p), img)
        classical = ClassicalScorer().score(p).quality
        subject = SubjectSharpnessScorer().score(p, photo_name="bokeh.jpg")
    assert subject.ok
    assert subject.extra.get("subject") is True, "should have found a subject"
    assert subject.quality > classical, (
        f"subject-aware {subject.quality:.0f} should beat whole-frame "
        f"{classical:.0f} on a bokeh subject")


def test_scorer_falls_back_to_classical_with_no_subject():
    """A flat frame has no subject; the scorer must behave like classical, so
    it never loses to classical on a frame it cannot judge."""
    if not _model_available():
        print("  SKIP  u2netp model or onnxruntime not available")
        return
    from ml.subject_sharpness import SubjectSharpnessScorer
    import scoring
    flat = np.full((600, 600, 3), 128, dtype=np.uint8)
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "flat.jpg"
        cv2.imwrite(str(p), flat)
        result = SubjectSharpnessScorer().score(p, photo_name="flat.jpg")
        want = scoring.score_photo(p).blur
    assert result.extra.get("subject") is False
    assert abs(result.quality - want) < 1e-6, "fallback should equal classical"


def test_scorer_reports_a_bad_file_not_a_crash():
    if not _model_available():
        print("  SKIP  u2netp model or onnxruntime not available")
        return
    from ml.subject_sharpness import SubjectSharpnessScorer
    with tempfile.TemporaryDirectory() as folder:
        bad = Path(folder) / "broken.jpg"
        bad.write_bytes(b"not a jpeg")
        result = SubjectSharpnessScorer().score(bad)
    assert not result.ok and result.load_error


def test_scorer_name_is_subject():
    """The name is used as a CSV column and in the experiment table, so it is
    part of the contract. Checked without the model."""
    if not _ml_available():
        print("  SKIP  onnxruntime not available")
        return
    from ml.subject_sharpness import SubjectSharpnessScorer
    # Construct against a path that need not exist: the model is lazy.
    scorer = SubjectSharpnessScorer(model_path=MODEL_PATH)
    assert scorer.name == "subject"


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

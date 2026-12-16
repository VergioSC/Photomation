#!/usr/bin/env python3
"""Checks for the pure scoring core, and regression checks that it reproduces
the existing pipeline exactly.
Run: .venv/bin/python tests/test_scoring.py"""

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cull        # noqa: E402
import scoring     # noqa: E402
from scoring import PhotoScore, score_photo, decide, group_bursts  # noqa: E402


def scene(seed, size=600):
    """A repeatable photo-like image: smooth shapes, not pure noise.

    The same generator test_cull.py uses, so the two agree on what a photo is.
    """
    rng = np.random.default_rng(seed)
    small = rng.integers(20, 235, (12, 16, 3), dtype=np.uint8)
    return cv2.GaussianBlur(
        cv2.resize(small, (size, size * 3 // 4), interpolation=cv2.INTER_CUBIC), (0, 0), 3)


def _write_jpeg(folder, name, image):
    path = Path(folder) / name
    cv2.imwrite(str(path), image)
    return path


# --------------------------------------------------------- regression: scoring

def test_score_photo_reproduces_the_existing_measurements():
    """score_photo over a path must match cull's own functions to the bit, or
    the refactor changed a verdict. This is the whole point of Phase 0."""
    with tempfile.TemporaryDirectory() as folder:
        path = _write_jpeg(folder, "frame.jpg", scene(1))
        image, decode = cull.load_image(path)

        want_blur = cull.blur_score_of(image)
        want_sig = cull.signature_of(image)
        want_black, want_blown = cull.exposure_of(image)

        got = score_photo(path)

    assert got.ok, got.load_error
    assert got.blur == want_blur, f"blur drifted: {got.blur} vs {want_blur}"
    assert got.signature == want_sig, f"signature drifted: {got.signature} vs {want_sig}"
    assert got.black == want_black, f"black drifted: {got.black} vs {want_black}"
    assert got.blown == want_blown, f"blown drifted: {got.blown} vs {want_blown}"
    assert got.decode == decode, f"decode label drifted: {got.decode} vs {decode}"


def test_score_photo_fills_in_size_and_timing():
    with tempfile.TemporaryDirectory() as folder:
        path = _write_jpeg(folder, "frame.jpg", scene(2))
        got = score_photo(path)
    assert (got.width, got.height) == (600, 450), (got.width, got.height)
    assert got.elapsed_ms >= 0


def test_score_photo_from_bytes_matches_score_photo_from_path():
    """A worker gets bytes from S3, the CLI gets a path. They must agree."""
    with tempfile.TemporaryDirectory() as folder:
        path = _write_jpeg(folder, "frame.jpg", scene(3))
        from_path = score_photo(path)
        from_bytes = score_photo(path.read_bytes(), name="frame.jpg")
    assert from_bytes.blur == from_path.blur, (from_bytes.blur, from_path.blur)
    assert from_bytes.signature == from_path.signature
    assert from_bytes.black == from_path.black
    assert from_bytes.blown == from_path.blown


def test_score_photo_turns_a_bad_file_into_a_load_error_not_a_crash():
    """A worker must not die on one poison object. The error rides in the
    record, every measurement left at its default."""
    with tempfile.TemporaryDirectory() as folder:
        bad = Path(folder) / "broken.jpg"
        bad.write_bytes(b"this is not a JPEG")
        got = score_photo(bad)
    assert not got.ok
    assert got.load_error
    assert got.blur == 0.0 and got.signature == 0


def test_score_photo_rejects_an_unsupported_byte_format():
    got = score_photo(b"\x00\x01\x02", name="notes.txt")
    assert not got.ok and "unsupported" in got.load_error


def test_score_photo_writes_nothing_to_disk():
    """No global state, no side effects: the temp file for RAW/HEIC-from-bytes
    must be cleaned up, and a path/JPEG decode must touch nothing at all."""
    with tempfile.TemporaryDirectory() as folder:
        path = _write_jpeg(folder, "frame.jpg", scene(4))
        before = sorted(p.name for p in Path(folder).iterdir())
        score_photo(path)
        score_photo(path.read_bytes(), name="frame.jpg")
        after = sorted(p.name for p in Path(folder).iterdir())
    assert before == after, f"score_photo left files behind: {set(after) - set(before)}"


# -------------------------------------------------------- regression: decision

def test_decide_matches_the_cli_rule():
    """cull.main keeps on `score >= threshold`. The boundary is a keep."""
    assert decide(150.0, 100) == "keep"
    assert decide(100.0, 100) == "keep", "the threshold itself is a keep"
    assert decide(99.9, 100) == "reject"


def test_decide_accepts_a_photoscore_or_a_bare_number():
    s = PhotoScore(name="x", blur=120.0)
    assert decide(s, 100) == "keep"
    assert decide(120.0, 100) == "keep"


def test_decide_rejects_a_photo_that_would_not_load():
    s = PhotoScore(name="x", load_error="could not decode")
    assert decide(s, 0) == "reject", "a photo with nothing to measure is not a keep"


# ---------------------------------------------------------- regression: bursts

def _scored(name, signature, blur=0.0):
    return PhotoScore(name=name, signature=signature, blur=blur)


def test_group_bursts_matches_the_dashboard_rule():
    """Reproduces findBursts() in static/js/dashboard.js: consecutive frames
    within BURST_BITS of the PREVIOUS frame, a run of >1 is a burst."""
    scores = [
        _scored("a.jpg", 0b0000, blur=10),   # start of a burst
        _scored("b.jpg", 0b0001, blur=50),   # 1 bit from a -> same burst, sharpest
        _scored("c.jpg", 0b0011, blur=20),   # 1 bit from b -> same burst
        _scored("d.jpg", 0xFFFF_FFFF_FFFF_FFFF, blur=99),  # far away -> lone frame
        _scored("e.jpg", 0xFFFF_FFFF_FFFF_FFF0, blur=30),  # near d
        _scored("f.jpg", 0xFFFF_FFFF_FFFF_FFF1, blur=40),  # near e -> burst d? no:
    ]
    bursts = group_bursts(scores)
    # a,b,c are one burst; d,e,f are another (d-e within 10, e-f within 10).
    assert len(bursts) == 2, [b.members for b in bursts]
    assert bursts[0].members == ("a.jpg", "b.jpg", "c.jpg")
    assert bursts[0].pick == "b.jpg", "the sharpest frame is the pick"
    assert bursts[1].members == ("d.jpg", "e.jpg", "f.jpg")
    assert bursts[1].pick == "d.jpg"


def test_a_lone_frame_is_not_a_burst():
    scores = [
        _scored("solo.jpg", 0b0000, blur=10),
        _scored("other.jpg", 0xFFFF_FFFF_FFFF_FFFF, blur=10),
    ]
    assert group_bursts(scores) == []


def test_bursts_compare_to_the_previous_frame_not_the_first():
    """A burst may drift frame to frame: each is within 10 bits of the one
    before it even when the ends are more than 10 bits apart."""
    scores = [
        _scored("a.jpg", 0x0000_0000_0000_0000, blur=1),
        _scored("b.jpg", 0x0000_0000_0000_00FF, blur=2),   # 8 bits from a
        _scored("c.jpg", 0x0000_0000_0000_FF00, blur=3),   # 16 bits from a, 16 from b... 
    ]
    # a-b is 8 bits (join). b-c: 0x00FF ^ 0xFF00 = 0xFFFF = 16 bits -> c breaks.
    bursts = group_bursts(scores)
    assert len(bursts) == 1 and bursts[0].members == ("a.jpg", "b.jpg"), \
        [b.members for b in bursts]


def test_a_failed_photo_breaks_a_run_and_never_joins_one():
    """Failed photos carry signature 0; two in a row must not read as a burst
    of identical frames."""
    scores = [
        _scored("a.jpg", 0b0001, blur=10),
        _scored("b.jpg", 0b0001, blur=10),          # same -> burst with a
        PhotoScore(name="bad1.jpg", load_error="x"),  # breaks the run
        PhotoScore(name="bad2.jpg", load_error="x"),  # must not pair with bad1
        _scored("c.jpg", 0b0001, blur=10),
        _scored("d.jpg", 0b0001, blur=10),          # same -> burst with c
    ]
    bursts = group_bursts(scores)
    assert len(bursts) == 2, [b.members for b in bursts]
    assert bursts[0].members == ("a.jpg", "b.jpg")
    assert bursts[1].members == ("c.jpg", "d.jpg")


def test_group_bursts_needs_no_filesystem_and_no_globals():
    """It is a pure function of its argument: same input, same output, twice."""
    scores = [_scored("a.jpg", 0b0000, blur=10), _scored("b.jpg", 0b0001, blur=20)]
    assert group_bursts(scores) == group_bursts(scores)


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

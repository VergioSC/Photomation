#!/usr/bin/env python3
"""Checks for the blind labelling tool. The most important one asserts that the
tool exposes no score of any kind - its blindness is a correctness property,
not just a UI choice.
Run: .venv/bin/python tests/test_label_tool.py"""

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
sys.path.insert(0, str(ROOT / "eval"))
sys.path.insert(0, str(ROOT / "eval" / "label_tool"))


def _make_shoot(folder, shoot_id="demo", count=4):
    photos = Path(folder) / "photos" / shoot_id
    data = Path(folder) / "data"
    photos.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1)
    for i in range(count):
        small = rng.integers(20, 235, (12, 16, 3), dtype=np.uint8)
        img = cv2.resize(small, (400, 300), interpolation=cv2.INTER_CUBIC)
        cv2.imwrite(str(photos / f"p{i:02d}.jpg"), img)
    return photos, data


def _client(folder, shoot_id="demo", split="test"):
    os.environ["PHOTOMATION_SHOOT"] = shoot_id
    os.environ["PHOTOMATION_EVAL_PHOTOS"] = str(Path(folder) / "photos")
    os.environ["PHOTOMATION_EVAL_DATA"] = str(Path(folder) / "data")
    os.environ["PHOTOMATION_LABELLER"] = "tester"
    os.environ["PHOTOMATION_SPLIT"] = split
    import label_app
    importlib.reload(label_app)
    label_app.app.config["TESTING"] = True
    return label_app.app.test_client()


# The forbidden words: anything that would reveal the system's own opinion of a
# photo. If any appear in what the blind endpoints return, the tool is no longer
# blind and the labels it collects are contaminated.
FORBIDDEN = ("score", "blur", "blown", "black", "signature",
             "verdict", "suggest", "decide", "reject", "threshold")


def test_the_tool_exposes_no_score_of_any_kind():
    with tempfile.TemporaryDirectory() as folder:
        _make_shoot(folder)
        client = _client(folder)
        blob = json.dumps(client.get("/api/photos").get_json()).lower()
    for word in FORBIDDEN:
        assert word not in blob, f"blindness broken: '{word}' leaked into /api/photos"


def test_photos_are_listed_in_order_with_no_verdicts_yet():
    with tempfile.TemporaryDirectory() as folder:
        _make_shoot(folder, count=4)
        client = _client(folder)
        data = client.get("/api/photos").get_json()
    assert data["total"] == 4
    assert data["photos"] == ["p00.jpg", "p01.jpg", "p02.jpg", "p03.jpg"]
    assert data["labelled"] == {}


def test_a_photo_comes_back_as_a_jpeg():
    with tempfile.TemporaryDirectory() as folder:
        _make_shoot(folder)
        client = _client(folder)
        reply = client.get("/api/photo/p00.jpg")
    assert reply.status_code == 200
    assert reply.data[:2] == b"\xff\xd8", "not a JPEG"


def test_labelling_persists_and_the_list_then_shows_it():
    with tempfile.TemporaryDirectory() as folder:
        _make_shoot(folder)
        client = _client(folder)
        assert client.post("/api/label",
                           json={"name": "p00.jpg", "label": "keep"}).status_code == 200
        assert client.post("/api/label",
                           json={"name": "p01.jpg", "label": "cull"}).status_code == 200
        data = client.get("/api/photos").get_json()
    assert data["labelled"] == {"p00.jpg": "keep", "p01.jpg": "cull"}


def test_undo_removes_a_verdict():
    with tempfile.TemporaryDirectory() as folder:
        _make_shoot(folder)
        client = _client(folder)
        client.post("/api/label", json={"name": "p00.jpg", "label": "cull"})
        client.post("/api/undo", json={"name": "p00.jpg"})
        data = client.get("/api/photos").get_json()
    assert data["labelled"] == {}


def test_an_invalid_label_is_refused():
    with tempfile.TemporaryDirectory() as folder:
        _make_shoot(folder)
        client = _client(folder)
        assert client.post("/api/label",
                           json={"name": "p00.jpg", "label": "maybe"}).status_code == 400


def test_a_name_outside_the_shoot_is_refused():
    """The name comes from the client, so a traversal attempt must not resolve."""
    with tempfile.TemporaryDirectory() as folder:
        _make_shoot(folder)
        client = _client(folder)
        reply = client.post("/api/label",
                            json={"name": "../../../etc/passwd", "label": "keep"})
    assert reply.status_code == 404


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

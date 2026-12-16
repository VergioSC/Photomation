#!/usr/bin/env python3
"""Checks for the evaluation dataset: schema round-trips, resumable labelling,
split-by-shoot, and lining labels up with predictions.
Run: .venv/bin/python tests/test_dataset.py"""

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

import dataset  # noqa: E402
from dataset import (Shoot, Label, load_shoot, save_shoot, paired_labels,  # noqa: E402
                     list_shoots, KEEP, CULL, TRAIN, TEST)


def test_a_shoot_round_trips_through_disk():
    with tempfile.TemporaryDirectory() as folder:
        shoot = Shoot(shoot_id="kl-wedding", split=TEST, labeller="vergio")
        shoot.set("DSC_0001.JPG", KEEP)
        shoot.set("DSC_0002.JPG", CULL)
        save_shoot(shoot, data_dir=folder)

        back = load_shoot("kl-wedding", data_dir=folder)
    assert back.shoot_id == "kl-wedding"
    assert back.split == TEST
    assert back.labeller == "vergio"
    assert back.verdict("DSC_0001.JPG") == KEEP
    assert back.verdict("DSC_0002.JPG") == CULL


def test_a_missing_shoot_loads_empty_not_an_error():
    """An unstarted shoot is not a failure - it is a shoot to begin."""
    with tempfile.TemporaryDirectory() as folder:
        shoot = load_shoot("never-labelled", data_dir=folder)
    assert shoot.shoot_id == "never-labelled"
    assert shoot.counts()["total"] == 0


def test_a_corrupt_file_is_loud_not_silent():
    """Silently starting over would throw away real labelling work."""
    with tempfile.TemporaryDirectory() as folder:
        bad = Path(folder) / "broken.labels.json"
        bad.write_text("{not valid json", encoding="utf-8")
        try:
            load_shoot("broken", data_dir=folder)
        except ValueError:
            return
    assert False, "a corrupt label file should raise, not be ignored"


def test_labelling_is_resumable():
    """Stop halfway, reload, and the verdicts already made are still there."""
    with tempfile.TemporaryDirectory() as folder:
        shoot = Shoot(shoot_id="s")
        shoot.set("a.jpg", KEEP)
        save_shoot(shoot, data_dir=folder)

        # A fresh session loads what was saved and continues.
        resumed = load_shoot("s", data_dir=folder)
        assert resumed.verdict("a.jpg") == KEEP
        resumed.set("b.jpg", CULL)
        save_shoot(resumed, data_dir=folder)

        final = load_shoot("s", data_dir=folder)
    assert final.counts() == {"keep": 1, "cull": 1, "total": 2}


def test_undo_takes_a_verdict_back():
    shoot = Shoot(shoot_id="s")
    shoot.set("a.jpg", KEEP)
    shoot.remove("a.jpg")
    assert shoot.verdict("a.jpg") is None
    shoot.remove("a.jpg")        # removing again is harmless


def test_setting_an_invalid_label_is_refused():
    shoot = Shoot(shoot_id="s")
    try:
        shoot.set("a.jpg", "maybe")
    except ValueError:
        return
    assert False, "an invalid label should have been refused"


def test_overwriting_a_verdict_keeps_the_latest():
    shoot = Shoot(shoot_id="s")
    shoot.set("a.jpg", KEEP)
    shoot.set("a.jpg", CULL)
    assert shoot.verdict("a.jpg") == CULL
    assert shoot.counts()["total"] == 1


def test_split_is_recorded_per_shoot_and_is_all_or_nothing():
    """A shoot is wholly train or wholly test. Leakage between the two is the
    thing split-by-shoot exists to prevent, so split lives on the shoot, never
    on a photo."""
    with tempfile.TemporaryDirectory() as folder:
        train = Shoot(shoot_id="shoot-a", split=TRAIN)
        test = Shoot(shoot_id="shoot-b", split=TEST)
        for s in (train, test):
            s.set("x.jpg", KEEP)
            save_shoot(s, data_dir=folder)
        a = load_shoot("shoot-a", data_dir=folder)
        b = load_shoot("shoot-b", data_dir=folder)
    assert a.split == TRAIN and b.split == TEST
    # The schema offers no per-photo split, by construction.
    assert not hasattr(a.labels["x.jpg"], "split")


def test_an_unknown_split_falls_back_to_train():
    shoot = Shoot.from_dict({"shoot_id": "s", "split": "validation", "labels": {}})
    assert shoot.split == TRAIN


def test_paired_labels_lines_up_only_photos_with_both():
    """Compare like with like: a photo must carry a human label AND a
    prediction to enter the comparison, and the order is stable."""
    shoot = Shoot(shoot_id="s")
    shoot.set("a.jpg", KEEP)
    shoot.set("b.jpg", CULL)
    shoot.set("c.jpg", KEEP)              # no prediction for c
    predictions = {"a.jpg": "keep", "b.jpg": "keep", "d.jpg": "cull"}  # d not labelled
    y_true, y_pred = paired_labels(shoot, predictions)
    assert y_true == [KEEP, CULL], y_true       # a, b in sorted order
    assert y_pred == [KEEP, KEEP], y_pred
    assert len(y_true) == len(y_pred) == 2


def test_save_is_atomic_and_leaves_no_part_file():
    with tempfile.TemporaryDirectory() as folder:
        shoot = Shoot(shoot_id="s")
        shoot.set("a.jpg", KEEP)
        save_shoot(shoot, data_dir=folder)
        leftovers = [p.name for p in Path(folder).glob("*.part")]
    assert leftovers == [], f"a temp file was left behind: {leftovers}"


def test_list_shoots_finds_every_label_file():
    with tempfile.TemporaryDirectory() as folder:
        for sid in ("beta", "alpha"):
            save_shoot(Shoot(shoot_id=sid), data_dir=folder)
        assert list_shoots(data_dir=folder) == ["alpha", "beta"]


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

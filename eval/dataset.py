#!/usr/bin/env python3
"""The evaluation dataset: ground-truth labels, kept outside the model's reach.

A label is one photographer's keep-or-cull verdict on one photo. This module is
the schema and the read/write for those labels, and nothing else - no Flask, no
scoring, no globals - so the labelling tool, the metrics script and the tests
all share one definition and one on-disk format.

Layout (photos stay OUTSIDE git; only labels and metadata are committed):

    eval/photos/<shoot_id>/...          the images              (gitignored)
    eval/data/<shoot_id>.labels.json    the verdicts for them   (committed)

One label file per shoot. A shoot is the unit of splitting: a whole shoot is
either train or test, never split across the two, because two frames of the
same burst in different splits would leak the answer from train into test. The
file records which split the shoot belongs to.

Label file shape:

    {
      "shoot_id": "kl-wedding-2026",
      "split": "test",
      "labeller": "vergio",
      "labels": {
        "DSC_0001.JPG": {
          "label": "keep",              # "keep" or "cull"
          "source": "human",
          "labelled_at": "2026-12-16T04:00:00+00:00"
        },
        ...
      }
    }
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

HERE = Path(__file__).resolve().parent
PHOTOS_DIR = HERE / "photos"
DATA_DIR = HERE / "data"

KEEP = "keep"
CULL = "cull"
LABELS = (KEEP, CULL)

TRAIN = "train"
TEST = "test"
SPLITS = (TRAIN, TEST)


def now_iso():
    """A timestamp labels can be compared and sorted by."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Label:
    """One verdict on one photo."""

    label: str                       # "keep" or "cull"
    source: str = "human"
    labelled_at: str = field(default_factory=now_iso)

    def to_dict(self):
        return {"label": self.label, "source": self.source,
                "labelled_at": self.labelled_at}

    @classmethod
    def from_dict(cls, data):
        return cls(
            label=str(data.get("label", "")).lower(),
            source=str(data.get("source", "human")),
            labelled_at=str(data.get("labelled_at", "")) or now_iso(),
        )

    @property
    def valid(self):
        return self.label in LABELS


@dataclass
class Shoot:
    """A shoot's labels and the split it belongs to.

    `labels` maps filename -> Label. A shoot in progress simply has fewer
    labels than it has photos; `labelled` and `remaining` report that so the
    tool can resume where it stopped.
    """

    shoot_id: str
    split: str = TRAIN
    labeller: str = ""
    labels: Dict[str, Label] = field(default_factory=dict)

    def set(self, filename, label, source="human"):
        """Record or overwrite a verdict. Returns the Label stored."""
        label = str(label).lower()
        if label not in LABELS:
            raise ValueError(f"label must be one of {LABELS}, got {label!r}")
        stored = Label(label=label, source=source, labelled_at=now_iso())
        self.labels[filename] = stored
        return stored

    def remove(self, filename):
        """Undo a verdict, so the labeller can take one back."""
        self.labels.pop(filename, None)

    def verdict(self, filename):
        label = self.labels.get(filename)
        return label.label if label else None

    def counts(self):
        keep = sum(1 for v in self.labels.values() if v.label == KEEP)
        cull = sum(1 for v in self.labels.values() if v.label == CULL)
        return {"keep": keep, "cull": cull, "total": len(self.labels)}

    def to_dict(self):
        return {
            "shoot_id": self.shoot_id,
            "split": self.split,
            "labeller": self.labeller,
            "labels": {name: lab.to_dict() for name, lab in self.labels.items()},
        }

    @classmethod
    def from_dict(cls, data):
        split = str(data.get("split", TRAIN)).lower()
        if split not in SPLITS:
            split = TRAIN
        labels = {
            name: Label.from_dict(value)
            for name, value in (data.get("labels") or {}).items()
        }
        return cls(
            shoot_id=str(data.get("shoot_id", "")),
            split=split,
            labeller=str(data.get("labeller", "")),
            labels=labels,
        )


def label_path(shoot_id, data_dir=None):
    return Path(data_dir or DATA_DIR) / f"{shoot_id}.labels.json"


def load_shoot(shoot_id, data_dir=None):
    """Load a shoot's labels, or an empty shoot if none exist yet.

    An empty-or-missing file is not an error: it is a shoot nobody has started
    labelling. A corrupt file IS an error - silently starting over would throw
    away an afternoon of labelling.
    """
    path = label_path(shoot_id, data_dir)
    if not path.is_file():
        return Shoot(shoot_id=shoot_id)
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return Shoot(shoot_id=shoot_id)
    data = json.loads(raw)       # a JSONDecodeError here is deliberately loud
    shoot = Shoot.from_dict(data)
    if not shoot.shoot_id:
        shoot.shoot_id = shoot_id
    return shoot


def save_shoot(shoot, data_dir=None):
    """Write a shoot's labels, atomically.

    Written beside the target and renamed, the same way app.py saves edits.json:
    a half-written labels file would corrupt real work, and rename is atomic on
    one filesystem. Returns the path written.
    """
    directory = Path(data_dir or DATA_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    target = label_path(shoot.shoot_id, directory)
    temporary = target.with_suffix(".json.part")
    temporary.write_text(json.dumps(shoot.to_dict(), indent=1) + "\n",
                         encoding="utf-8")
    temporary.replace(target)
    return target


def paired_labels(shoot, predictions):
    """Line up human labels with scorer predictions on the SAME photos.

    `predictions` maps filename -> "keep"/"cull". Returns (y_true, y_pred) as
    two equal-length lists over the photos that carry BOTH a human label and a
    prediction, in a stable order. Comparing a scorer to the ground truth, and
    one scorer to another, both go through this, so they always compare like
    with like.
    """
    y_true, y_pred = [], []
    for name in sorted(shoot.labels):
        if name not in predictions:
            continue
        truth = shoot.labels[name].label
        guess = str(predictions[name]).lower()
        if truth in LABELS and guess in LABELS:
            y_true.append(truth)
            y_pred.append(guess)
    return y_true, y_pred


def list_shoots(data_dir=None):
    """Every shoot that has a label file, as shoot_ids."""
    directory = Path(data_dir or DATA_DIR)
    if not directory.is_dir():
        return []
    return sorted(p.name[:-len(".labels.json")]
                  for p in directory.glob("*.labels.json"))

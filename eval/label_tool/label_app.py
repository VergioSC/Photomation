#!/usr/bin/env python3
"""Blind labelling tool: ground truth, captured with the scores hidden.

This is a SEPARATE Flask app from the main dashboard, on purpose. The whole
value of these labels is that they were made without seeing what the tool
thinks. So this app never imports the scorer, never computes a blur score, and
its photo endpoint returns a plain thumbnail with no number attached. A label
made here is uncontaminated by the system's own guess - which is the only kind
worth measuring against.

Run it on one shoot at a time:

    PHOTOMATION_SHOOT=kl-wedding \\
    .venv/bin/python eval/label_tool/label_app.py

Then open http://127.0.0.1:5001. One photo at a time, an index, and two
choices: Keep (K) or Cull (X). U undoes the last, S forces a save. Every
verdict autosaves to eval/data/<shoot_id>.labels.json, so closing the tab loses
nothing and reopening resumes where you stopped.

It reads photos from eval/photos/<shoot_id>/ and writes only the label file.
Photos are never modified.
"""

import os
import sys
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

import cull                      # noqa: E402  loaders + EXTENSIONS only
import dataset                   # noqa: E402
from storage import LocalStorage  # noqa: E402

app = Flask(__name__)

SHOOT_ID = os.environ.get("PHOTOMATION_SHOOT", "").strip()
PHOTOS_ROOT = Path(os.environ.get("PHOTOMATION_EVAL_PHOTOS", dataset.PHOTOS_DIR))
DATA_ROOT = Path(os.environ.get("PHOTOMATION_EVAL_DATA", dataset.DATA_DIR))
LABELLER = os.environ.get("PHOTOMATION_LABELLER", "").strip()
SPLIT = os.environ.get("PHOTOMATION_SPLIT", dataset.TRAIN).strip().lower()


def _store():
    """A read-only LocalStorage over this shoot's photo folder.

    Reused from the main app so RAW and HEIC render the same way, and so the
    thumbnail name is resolved by lookup (traversal-safe) rather than joined.
    """
    folder = PHOTOS_ROOT / SHOOT_ID
    return LocalStorage(input_dir=folder, output_dir=folder,
                        thumb_dir=folder / ".thumbs")


def _shoot():
    shoot = dataset.load_shoot(SHOOT_ID, data_dir=DATA_ROOT)
    if SPLIT in dataset.SPLITS:
        shoot.split = SPLIT
    if LABELLER:
        shoot.labeller = LABELLER
    return shoot


@app.get("/")
def index():
    return render_template("label.html", shoot_id=SHOOT_ID)


@app.get("/api/photos")
def api_photos():
    """The shoot's filenames in order, plus which already carry a verdict.

    Deliberately no scores, no flags, no suggested verdict - only the names and
    what the labeller themselves has already decided, so the tool can resume.
    """
    store = _store()
    shoot = _shoot()
    names = [ref.name for ref in store.list_photos()]
    done = {name: shoot.verdict(name) for name in names if shoot.verdict(name)}
    return jsonify({
        "shoot_id": SHOOT_ID,
        "split": shoot.split,
        "labeller": shoot.labeller,
        "photos": names,
        "labelled": done,
        "total": len(names),
    })


@app.get("/api/photo/<path:name>")
def api_photo(name):
    """One photo as a JPEG. No number of any kind rides along with it."""
    store = _store()
    ref = store.resolve(name)
    if ref is None:
        return jsonify({"error": "not found"}), 404
    try:
        data = store.scaled_bytes(ref, 1400)
    except cull.LoadError as exc:
        return jsonify({"error": str(exc)}), 422
    return Response(data, mimetype="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@app.post("/api/label")
def api_label():
    """Record one verdict and autosave. Body: {"name": ..., "label": keep|cull}.

    Resolved against the listing, so an unknown or unsafe name is refused. The
    whole shoot is rewritten atomically on every verdict - a shoot is at most a
    couple of thousand tiny records, so the simplest correct thing is also fast
    enough, and it means a crash never leaves a half-updated file.
    """
    body = request.get_json(silent=True) or {}
    name = body.get("name")
    label = str(body.get("label", "")).lower()
    if label not in dataset.LABELS:
        return jsonify({"error": f"label must be one of {dataset.LABELS}"}), 400

    store = _store()
    if store.resolve(name) is None:
        return jsonify({"error": "not a photo in this shoot"}), 404

    shoot = _shoot()
    shoot.set(name, label)
    dataset.save_shoot(shoot, data_dir=DATA_ROOT)
    return jsonify({"name": name, "label": label, "counts": shoot.counts()})


@app.post("/api/undo")
def api_undo():
    """Take back one verdict. Body: {"name": ...}."""
    body = request.get_json(silent=True) or {}
    name = body.get("name")
    shoot = _shoot()
    shoot.remove(name)
    dataset.save_shoot(shoot, data_dir=DATA_ROOT)
    return jsonify({"name": name, "counts": shoot.counts()})


def _check_config():
    if not SHOOT_ID:
        raise SystemExit(
            "Set PHOTOMATION_SHOOT to the shoot you are labelling, e.g.\n"
            "  PHOTOMATION_SHOOT=kl-wedding .venv/bin/python eval/label_tool/app.py")
    folder = PHOTOS_ROOT / SHOOT_ID
    if not folder.is_dir():
        raise SystemExit(f"No photo folder at {folder}. Put the shoot's photos "
                         f"there (it stays out of git).")


if __name__ == "__main__":
    _check_config()
    port = int(os.environ.get("PHOTOMATION_LABEL_PORT", "5001"))
    print(f"Blind labelling '{SHOOT_ID}' -> http://127.0.0.1:{port}")
    print(f"Photos from {PHOTOS_ROOT / SHOOT_ID}")
    print(f"Labels to   {dataset.label_path(SHOOT_ID, DATA_ROOT)}")
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)

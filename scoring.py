#!/usr/bin/env python3
"""The pure scoring core: no global state, no filesystem side effects.

This is the piece a cloud worker runs. `cull.py` still holds the image loaders
and the CLI; the actual measurements - sharpness, signature, exposure - live
there and are imported here so there is exactly one implementation of each.
What this module adds is a worker-safe shape around them:

    score_photo(source) -> PhotoScore     one photo in, one record out
    decide(score, threshold) -> "keep"/"reject"
    group_bursts(scores) -> [Burst]       the fan-in step, needs all scores

`score_photo` takes a path OR raw bytes, catches its own errors into the
returned record rather than raising, and times itself. It touches no module
global and writes nothing to disk (the only exception is an internal temp file
for RAW/HEIC-from-bytes, which it always removes), so it is safe to call from
many threads or processes at once - which is exactly what Phase 3 does.

Decode behaviour is identical to the existing pipeline: the same loaders, the
same reduced-size JPEG/PNG decode, the same measurements. test_scoring.py pins
that: score_photo over a path must reproduce cull.blur_score_of /
signature_of / exposure_of to the bit, and group_bursts must reproduce the
dashboard's client-side grouping.
"""

import os
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cull


# Two frames count as the same shot when at most this many of the 64 signature
# bits differ. Measured on a real shoot: five frames of one scene sat 2-8 bits
# apart and every unrelated frame was 23 or more, so anywhere in that gap
# works. This is BURST_BITS in static/js/dashboard.js; the two must agree or
# the server and the browser would group a shoot differently.
BURST_BITS = 10


@dataclass(frozen=True)
class PhotoScore:
    """One photo's measurements, or the reason it could not be read.

    `signature` is the 64-bit dHash as an int (serialise it to hex at an API
    boundary - a JavaScript number cannot hold 64 bits). When `load_error` is
    set, every measurement is left at its default and only `name`, `load_error`
    and `elapsed_ms` are meaningful.
    """

    name: str
    width: int = 0
    height: int = 0
    blur: float = 0.0
    signature: int = 0
    black: float = 0.0            # share of the frame crushed to black
    blown: float = 0.0            # share of the frame blown to white
    decode: str = ""              # how it was decoded: "full", "1/2", "raw-preview"...
    load_error: Optional[str] = None
    elapsed_ms: float = 0.0

    @property
    def ok(self) -> bool:
        return self.load_error is None

    @property
    def signature_hex(self) -> str:
        """The signature as 16 hex digits, for JSON that JavaScript will read."""
        return f"{self.signature:016x}"


def _decode_bytes(name, data):
    """Turn raw bytes into a BGR image, reusing cull's loaders.

    JPEG and PNG decode straight from memory. RAW and HEIC are written to a
    temp file first, because rawpy and pillow-heif open files by path - the
    same reason storage_s3 syncs the bucket to disk. The temp file is always
    removed, so this leaves nothing behind.
    """
    suffix = Path(name).suffix.lower()
    if suffix in cull.SIMPLE_EXTENSIONS:
        import cv2
        import numpy as np
        array = np.frombuffer(data, dtype=np.uint8)
        image = cv2.imdecode(array, cv2.IMREAD_COLOR)
        if image is None:
            raise cull.LoadError("could not decode")
        return image, "full"

    if suffix in cull.EXTENSIONS:
        # RAW / HEIC: libraries want a path. Write, load, delete.
        handle = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
        try:
            handle.write(data)
            handle.close()
            return cull.load_image(Path(handle.name))
        finally:
            try:
                os.unlink(handle.name)
            except OSError:
                pass

    raise cull.LoadError(f"unsupported format: {suffix or '(none)'}")


def score_photo(source, name=None) -> PhotoScore:
    """Measure one photo. Never raises - a bad file comes back as a load_error.

    `source` is a path (str or Path) or raw bytes. When it is bytes, `name`
    gives the filename so the format can be told from its extension; a path
    carries its own name. The measurements - sharpness, signature, exposure,
    pixel size - are exactly those the existing pipeline computes, so a
    PhotoScore over a path matches cull.blur_score_of / signature_of /
    exposure_of on the same file.
    """
    start = time.perf_counter()

    if isinstance(source, (bytes, bytearray, memoryview)):
        display_name = name or "(bytes)"
        try:
            image, decode = _decode_bytes(display_name, bytes(source))
        except cull.LoadError as exc:
            return PhotoScore(name=display_name, load_error=str(exc),
                              elapsed_ms=(time.perf_counter() - start) * 1000)
    else:
        path = Path(source)
        display_name = name or path.name
        try:
            image, decode = cull.load_image(path)
        except cull.LoadError as exc:
            return PhotoScore(name=display_name, load_error=str(exc),
                              elapsed_ms=(time.perf_counter() - start) * 1000)

    height, width = image.shape[:2]
    blur = cull.blur_score_of(image)
    signature = cull.signature_of(image)
    black, blown = cull.exposure_of(image)

    return PhotoScore(
        name=display_name,
        width=int(width),
        height=int(height),
        blur=float(blur),
        signature=int(signature),
        black=float(black),
        blown=float(blown),
        decode=decode,
        load_error=None,
        elapsed_ms=(time.perf_counter() - start) * 1000,
    )


def decide(score, threshold) -> str:
    """The keep / reject call for one photo, given a sharpness threshold.

    `score` is a PhotoScore or a bare blur number, so this works whether or not
    scoring has been wrapped yet. The rule is the pipeline's: a photo is kept
    when its sharpness is at or above the threshold (cull.main uses
    `score >= threshold`). A photo that would not load is rejected - there is
    nothing to keep.
    """
    if isinstance(score, PhotoScore):
        if not score.ok:
            return "reject"
        blur = score.blur
    else:
        blur = float(score)
    return "keep" if blur >= threshold else "reject"


@dataclass(frozen=True)
class Burst:
    """A run of consecutive frames of the same shot.

    `members` are names in capture order; `pick` is the sharpest of them, the
    frame worth keeping. A burst always has more than one member - a lone frame
    is not a burst.
    """

    id: int
    members: tuple = field(default_factory=tuple)
    pick: str = ""


def group_bursts(scores, bits=BURST_BITS):
    """Group an ORDERED list of PhotoScores into bursts of the same shot.

    This is the fan-in step: it needs every score at once, in capture order.
    The rule matches the dashboard's findBursts() exactly, so the server and
    the browser never disagree:

      - walk the list in order; a photo joins the current run when its
        signature is within `bits` of the LAST photo already in the run (not
        the run's first - a burst can drift frame to frame);
      - a run of two or more frames is a burst; a lone frame is not;
      - the pick is the highest-blur frame, ties keeping the earlier one.

    Photos that failed to load carry signature 0; two such in a row would read
    as identical, so they are never allowed to join or start a run.
    """
    groups = []
    run = []

    def close():
        if len(run) > 1:
            groups.append(list(run))

    for photo in scores:
        if not photo.ok:
            close()
            run.clear()
            continue
        if not run:
            run.append(photo)
            continue
        if cull.signature_distance(run[-1].signature, photo.signature) <= bits:
            run.append(photo)
        else:
            close()
            run.clear()
            run.append(photo)
    close()

    bursts = []
    for group_id, group in enumerate(groups):
        pick = group[0]
        for photo in group[1:]:
            if photo.blur > pick.blur:
                pick = photo
        bursts.append(Burst(
            id=group_id,
            members=tuple(p.name for p in group),
            pick=pick.name,
        ))
    return bursts

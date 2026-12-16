#!/usr/bin/env python3
"""One interface over every way of scoring a photo, so they can be compared.

The thesis compares the classical scorer against ML scorers on the same
photos. That comparison is only fair if every scorer is driven the same way, so
they all implement one interface:

    scorer.score(source) -> ScoreResult      one photo, one result
    scorer.name                               a label for tables and CSVs

A ScoreResult carries whatever a scorer produces: a `quality` number (higher is
a better keeper, same direction as the classical blur score), an optional
`embedding` (for near-duplicate detection), and the raw PhotoScore when one was
computed. A scorer fills in only the fields it has - the classical scorer has
no embedding, an embedding-only scorer may leave quality at 0 - and the harness
reads only the fields a given comparison needs.

Decisions (keep vs cull) are NOT baked into a scorer. A scorer produces a
number; turning numbers into verdicts at a threshold is the evaluation's job
(eval/score_baseline.py already does this for the classical scorer), so that
the threshold can be tuned on train and reported on test for every scorer
identically. ClassicalScorer therefore exposes the same blur number Phase 0
produces, and nothing more.

Everything here is pure and worker-safe: no global state, no filesystem side
effects beyond a model file a scorer loads once at construction.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scoring  # noqa: E402  the Phase 0 pure core


@dataclass(frozen=True)
class ScoreResult:
    """What a scorer produced for one photo.

    `quality` - higher means a better keeper, the same direction as the
                classical blur score, so a single threshold rule works across
                scorers. 0.0 when a scorer does not produce a quality number.
    `embedding` - a vector for near-duplicate comparison, or None.
    `photo_score` - the raw Phase 0 PhotoScore when one was computed, so the
                classical measurements (signature, exposure) stay available.
    `load_error` - set when the photo could not be read; quality is then
                meaningless and the photo is a reject by default.
    `extra` - scorer-specific detail for the report (e.g. subject-region vs
                whole-frame sharpness), never required by the harness.
    """

    name: str
    quality: float = 0.0
    embedding: Optional[Sequence[float]] = None
    photo_score: Optional["scoring.PhotoScore"] = None
    load_error: Optional[str] = None
    elapsed_ms: float = 0.0
    extra: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.load_error is None


class Scorer:
    """The interface every scorer implements. Subclasses override `score`."""

    #: A short label used in tables, CSV columns and ADRs.
    name: str = "scorer"

    def score(self, source, photo_name=None) -> ScoreResult:
        """Score one photo. `source` is a path or bytes, as score_photo takes.

        Must never raise on a bad photo: a file that will not load comes back
        as a ScoreResult with `load_error` set, so one poison object cannot
        stop a batch - the same contract as scoring.score_photo.
        """
        raise NotImplementedError

    def score_many(self, sources):
        """Score a sequence of (name, source) pairs, in order.

        A plain loop by default. A scorer that batches inference (most ML
        models are far faster on a batch than one-at-a-time) overrides this.
        """
        return [self.score(src, photo_name=name) for name, src in sources]


class ClassicalScorer(Scorer):
    """The Phase 0 classical scorer, behind the Scorer interface.

    Its quality IS the Laplacian blur score, unchanged, so comparing
    ClassicalScorer to an MLScorer compares like with like: the ML scorer has
    to beat this exact number on held-out shoots to earn its place.
    """

    name = "classical"

    def score(self, source, photo_name=None) -> ScoreResult:
        ps = scoring.score_photo(source, name=photo_name)
        return ScoreResult(
            name=self.name,
            quality=ps.blur,
            embedding=None,
            photo_score=ps,
            load_error=ps.load_error,
            elapsed_ms=ps.elapsed_ms,
        )


def predictions_from_results(results, threshold):
    """Turn a list of ScoreResults into {name: "keep"|"cull"} at a threshold.

    Mirrors eval/score_baseline.decide: keep when quality >= threshold, and a
    photo that failed to load is a cull (there is nothing to keep). Used by the
    experiment harness so every scorer's verdicts are produced identically.
    """
    out = {}
    for r in results:
        key = r.photo_score.name if r.photo_score else r.name
        if not r.ok:
            out[key] = "cull"
        else:
            out[key] = "keep" if r.quality >= threshold else "cull"
    return out

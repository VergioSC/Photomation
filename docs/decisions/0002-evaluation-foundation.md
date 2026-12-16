# 0002 — Evaluation foundation: blind labels, split by shoot, bootstrap CIs

- Status: accepted
- Date: 2026-12-16
- Phase: 1 (dataset and evaluation foundation)

## Context

The thesis claims an ML scorer improves on the classical one. That claim is only
worth making if accuracy is measured against ground truth that the system did
not influence, on photos the tuning never saw, with a difference that is
unlikely to be noise. Phase 1 builds that measurement apparatus before any ML
exists, so the classical baseline is recorded honestly first.

Three design choices carry most of the honesty.

## Decision 1 — Labelling is blind, enforced in code

The labelling tool shows one photo, an index, and Keep / Cull. It shows no
score, no flag, no suggested verdict. A label made while the labeller can see
the tool's own guess is contaminated: it measures agreement with the tool, not
the tool's agreement with a human.

Options considered:
1. Reuse the main dashboard and hide the scores in the UI. Rejected: the scores
   still travel to the browser, one CSS change away from visible, and the
   dashboard is in scope-frozen territory.
2. A separate app that never computes or returns a score. (chosen)

The tool is a standalone Flask app under `eval/label_tool/`. It imports the
image loaders for decoding and `dataset` for storage, but never imports the
scorer; its `/api/photos` and `/api/photo` endpoints carry no number. A
regression test (`tests/test_label_tool.py`) asserts that the listing payload
contains none of a list of forbidden words (`score`, `blur`, `signature`,
`verdict`, `threshold`, …), so blindness is a property CI enforces, not a habit.

## Decision 2 — Split by shoot, never by photo

A burst fires near-identical frames. Splitting photos individually would put one
frame of a burst in train and its twin in test, so the tuning effectively sees
the test photo — leakage that inflates the test score. Whole shoots are assigned
to `train` or `test`; the split lives on the shoot in the schema, and there is
no per-photo split field to set by accident (a test asserts this). The report's
test numbers therefore come only from shoots the threshold tuning never touched.

## Decision 3 — Threshold tuned on train, reported on test

The classical scorer needs a sharpness threshold to turn a score into a verdict.
A threshold chosen to fit the same photos it is judged on flatters the result.
So `score_baseline.py` picks the threshold that maximises F1 on the **train**
shoots and reports metrics at that threshold on the **test** shoots. A `--self`
flag tunes and reports on one shoot for convenience on a single shoot, and the
tool prints "tuned and reported on itself (optimistic)" so the report cannot
quote that number as if it were held-out. `--threshold` pins a value and skips
tuning entirely.

## Decision 4 — Metrics framed around the photographer's cost

Positive class is **cull**. Precision, recall and F1 are reported for it, but a
single F1 hides which error dominates, so two plain numbers are reported
separately:

- **keepers destroyed** (= false positives): keepers the tool wrongly culled.
  The error a photographer feels. Originals are never deleted, so this is a bad
  suggestion rather than a lost photo, but it is still the number that matters
  most.
- **culls found** (= true positives): the work the tool actually saved.

## Decision 5 — Paired bootstrap confidence intervals

When Phase 2 compares two scorers, the difference in a metric is reported with a
paired bootstrap 95% interval (`metrics.paired_bootstrap`). Paired because both
scorers saw the same photos: resampling the photos once and scoring both on that
resample accounts for the shared difficulty of the set, where resampling each
scorer independently would not. A difference is only claimed when the interval
excludes zero. The bootstrap is seeded, so an interval is reproducible.

## Consequences

- There is now a committed, version-controlled ground truth (label JSON per
  shoot) and a reproducible way to turn it into accuracy numbers, before any ML.
- `eval/` is a self-contained package: `dataset.py` (schema + IO),
  `metrics.py` (pure numbers), `score_baseline.py` (the baseline run),
  `label_tool/` (blind capture). None of it touches the main app or the
  scope-frozen modules.
- The real numbers need real labelled shoots (target ≥ 5 shoots, ~1,500 photos,
  some held out as test). The code is verified on synthetic shoots in the
  sandbox; the thesis figures come from the actual dataset, labelled with the
  tool.
- Blindness, split-by-shoot, and the metric definitions are pinned by tests
  (`test_label_tool.py`, `test_dataset.py`, `test_metrics.py`), so a later
  change that quietly breaks one will fail CI.

## Not done here

No charts (Phase 4 owns plotting; no plotting dependency added). No ML. The
bootstrap comparison is implemented and tested but only exercised for real in
Phase 2, when there is a second scorer to compare against.

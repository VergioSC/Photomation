# 0004 — Candidate 1: subject-aware sharpness (U²-Net)

- Status: accepted (implemented; held-out result pending real labelled shoots)
- Date: 2026-12-16
- Phase: 2 (ML scoring stage), first candidate

## Context

The classical scorer measures Laplacian edge energy across the whole frame.
Its documented blind spot (README, "Known limitation"): a portrait with heavy
bokeh, a minimalist shot with lots of empty sky, or a low-contrast foggy scene
all score low while being perfectly sharp, because most of the frame carries
little edge energy even though the subject is crisp. The first ML candidate
targets exactly this: judge sharpness where the subject is, not across the
whole frame.

## Options

**Finding the subject**
1. **A salient-object model (U²-Net).** (chosen) Outputs a per-pixel map of the
   main subject. The README already measured `u2netp` (4.4MB, loads in
   `cv2.dnn`, ~163ms at 320×320) for masks, so it is a known quantity here.
2. A face detector. Too narrow - many keepers are not portraits (a sharp bird
   on a soft background, a detailed object). Saliency covers portraits and
   non-portraits alike.
3. A general object detector (YOLO etc.). Heavier, and gives boxes not pixels;
   a box around a thin subject includes a lot of background.

**Which U²-Net**
- `u2netp` (the small "portable" variant, ~4.4MB) over full U²-Net (~168MB):
  CPU-friendly, small enough to bake into the Phase 3 worker image, and the
  variant the project already evaluated.

## Decision

Implement `ml/subject_sharpness.SubjectSharpnessScorer`:

1. Run `u2netp` (ONNX, CPU) on the frame to get a saliency map.
2. Threshold it at 50% of its own peak to get a subject mask; the cut is
   relative to the map's max because U²-Net's output range varies per image.
3. Measure Laplacian variance **inside the mask**, on the same 1000px-normalised
   frame the classical scorer uses, so the number is in the same units and a
   single threshold rule serves both scorers.
4. **Fall back to the whole-frame classical score** when the subject mask covers
   less than 1% of the frame (no confident subject) or has too few pixels. This
   guarantees the scorer never does worse than classical on a frame it cannot
   judge - it only changes the score when it has a real subject to point at.

The reported `quality` is a Laplacian variance, same direction as classical
(higher = sharper keeper), so `eval/run_experiment.py` compares the two with
one threshold rule and a paired bootstrap CI.

### Model provenance and licence

- **Model:** U²-Net small (`u2netp`), salient object detection
  (Qin et al., *Pattern Recognition* 106, 2020).
- **Licence:** Apache-2.0 (the upstream `xuebinqin/U-2-Net` repo). Permissive;
  fine for academic and commercial use. Recorded in `docs/licences.md`.
- **File:** `u2netp.onnx`, 4,574,861 bytes,
  SHA-256 `309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8`.
  Registered in `ml/download_models.py`; fetched and checksum-verified, never
  committed.
- Verified to run CPU inference on Python 3.14.4 (input `1×3×320×320`, seven
  deep-supervision outputs; the first is the fused saliency map).

## Consequences

- The scorer demonstrably does what it claims: on a synthetic bokeh frame
  (sharp subject on a 15px-blurred background), subject-aware sharpness scored
  the subject ~48,600 against the classical whole-frame ~4,400 - the background
  no longer drags the score down. A test pins this behaviour.
- It adds ~4.4MB of weights and a U²-Net forward pass per photo (hundreds of ms
  on CPU) on top of the classical decode. The experiment records that latency
  so the cost is visible in the comparison.
- Because of the fallback, the scorer is a strict "classical, but better on
  frames with a clear subject" - it cannot regress a no-subject frame.

## Honesty: result not yet established

Whether subject-aware sharpness actually **beats classical on held-out,
human-labelled shoots** is not yet known - there is no labelled dataset in the
development sandbox. The machinery is verified; the real number comes from
running `eval/run_experiment.py --scorer classical --scorer subject` on the
labelled shoots from Phase 1. If it does not beat classical on real data, this
ADR will be updated to say so and the candidate dropped, per the Phase 2 rule
("keep only what improves held-out results"). On a synthetic set where both
scorers separate the classes perfectly, the measured difference was +0.000 F1 -
as expected, because the synthetic case does not exercise the blind spot the way
real bokeh does.

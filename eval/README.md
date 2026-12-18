# Evaluation

How culling accuracy is measured, honestly, before any ML is involved. The
numbers here are the baseline the ML scorer (Phase 2) must beat, and the method
is built so that "it beat the baseline" means something.

## Layout

```
eval/
  photos/<shoot_id>/...          the images                 (gitignored, private)
  data/<shoot_id>.labels.json    the photographer's verdicts (committed)
  label_tool/                    the blind labelling web app
  dataset.py                     schema + read/write for label files
  metrics.py                     precision/recall/F1, keepers destroyed, CIs
  score_baseline.py              score a shoot with the classical baseline
```

**Photos never go in git.** They are private, and often large. Only the label
files and this metadata are committed (`.gitignore` enforces it:
`eval/photos/` and `eval/data/` image data stay out). The label files are small
JSON and are the thing worth version-controlling.

## The label schema

One file per shoot, `eval/data/<shoot_id>.labels.json`:

```json
{
  "shoot_id": "kl-wedding-2026",
  "split": "test",
  "labeller": "vergio",
  "labels": {
    "DSC_0001.JPG": {
      "label": "keep",
      "source": "human",
      "labelled_at": "2026-12-16T04:00:00+00:00"
    }
  }
}
```

| Field | Meaning |
|---|---|
| `shoot_id` | The shoot. Also the photo sub-folder name and the split unit. |
| `split` | `train` or `test`. **On the shoot, never on a photo** — see below. |
| `labeller` | Who labelled it, for the report. |
| `labels` | filename → `{label, source, labelled_at}`. |
| `label` | `keep` or `cull` (the photographer's verdict). |
| `source` | `human` for a hand label. Leaves room for other sources later. |
| `labelled_at` | ISO-8601 UTC, so labels can be ordered and audited. |

## Split by shoot, not by photo

Whole shoots go to `train` or `test`; a shoot is never split across the two.
A burst fires near-identical frames, so putting one frame of a burst in train
and another in test leaks the answer: the model effectively sees the test photo
during tuning. Reserving whole shoots as a held-out test set is the only way the
test number reflects photos the tuning never touched. The split lives on the
shoot in the schema, by construction, so a per-photo split cannot be written by
accident.

Aim for at least 5 shoots and roughly 1,500 photos, with a few whole shoots held
out as test.

## Labelling a shoot (blind)

The labelling tool shows one photo, an index, and two choices — and **no scores,
flags, or system guesses of any kind**. That blindness is the point: a label
made while seeing the tool's own verdict is contaminated and cannot fairly judge
the tool. It is a separate app that never imports the scorer.

```bash
# Put the shoot's photos in eval/photos/<shoot_id>/ first.
PHOTOMATION_SHOOT=kl-wedding-2026 \
PHOTOMATION_LABELLER=vergio \
PHOTOMATION_SPLIT=test \
.venv/bin/python eval/label_tool/label_app.py
# open http://127.0.0.1:5001
```

Keys: **K** keep, **X** cull, **U** undo, **S** save (every verdict autosaves
anyway), **←/→** move without deciding. It resumes at the first unlabelled photo,
so you can stop and come back.

## The accuracy baseline

Score a labelled shoot with the classical Laplacian scorer and compare to the
labels. The threshold is **tuned on train shoots and reported on test shoots**,
so the headline number is not flattered by fitting the same photos it is judged
on.

```bash
# tune on train shoots, report on test shoots (the honest number):
.venv/bin/python eval/score_baseline.py

# one shoot, tuned and reported on itself (optimistic — say so in the report):
.venv/bin/python eval/score_baseline.py --shoot kl-wedding-2026 --self

# a fixed threshold, no tuning:
.venv/bin/python eval/score_baseline.py --threshold 100
```

## What the metrics mean

Culling is framed as detecting the **cull** class (positive = cull).

- **precision (cull)** — of the photos the tool said to cull, how many really
  were culls. Low precision means it bins keepers.
- **recall (cull)** — of the real culls, how many the tool found. Also reported
  as **culls found**.
- **F1 (cull)** — the balance of the two.
- **keepers destroyed** — keepers the tool wrongly culled, reported on its own
  because it is the error a photographer actually feels. Originals are never
  deleted, so this is a bad *suggestion*, not a lost photo — but it is still the
  number that matters most.
- **confusion matrix** — the full tp/fp/fn/tn.

When two scorers are compared on the same photos (Phase 2), the difference comes
with a **paired bootstrap 95% confidence interval**. A difference is only
claimed when the interval excludes zero.

## Comparing scorers (Phase 2)

`eval/run_experiment.py` runs every available scorer over the labelled shoots,
tuning each threshold on train and reporting on test, and compares each to the
classical baseline with a paired bootstrap CI:

```bash
.venv/bin/pip install -r requirements-ml.txt       # once
.venv/bin/python ml/download_models.py             # fetch model weights (checksummed)

.venv/bin/python eval/run_experiment.py                      # all scorers
.venv/bin/python eval/run_experiment.py --scorer classical --scorer subject
.venv/bin/python eval/run_experiment.py --csv bench/results/experiment.csv
```

Scorers available so far:

- **classical** — the Phase 0 Laplacian sharpness, the baseline to beat.
- **subject** — subject-aware sharpness (U²-Net finds the subject; sharpness is
  measured inside it, not across the whole frame). Targets the classical
  scorer's blind spot on bokeh portraits and empty-sky shots. Falls back to the
  whole-frame score when there is no confident subject, so it never scores worse
  than classical on a frame it cannot judge.

The table marks a scorer `*` when its 95% CI for the F1 difference from
classical excludes zero. A scorer that does not beat classical is shown plainly
— that is a real result, not a bug.

#!/usr/bin/env python3
"""Score a labelled shoot with the classical baseline and report accuracy.

This is the accuracy baseline the ML scorer (Phase 2) must beat. It scores
every photo in a shoot with scoring.score_photo - the classical Laplacian
sharpness - turns each score into a keep/cull verdict with a threshold, and
compares those verdicts to the photographer's own labels.

The honest part is the threshold. A sharpness threshold is a free parameter: if
it is chosen to fit the same photos it is then judged on, the accuracy is
flattered. So the threshold is TUNED on train shoots (the value that maximises
F1 on their labels) and REPORTED on test shoots the tuning never saw. Pass
--threshold to pin it instead, or --self to tune and report on one shoot (handy
for a single shoot, but say so in the report - it is optimistic).

    # tune on all train shoots, report on all test shoots:
    .venv/bin/python eval/score_baseline.py

    # one shoot, tuned and reported on itself (optimistic):
    .venv/bin/python eval/score_baseline.py --shoot kl-wedding --self

    # a fixed threshold, no tuning:
    .venv/bin/python eval/score_baseline.py --threshold 100

Photos must sit in eval/photos/<shoot_id>/ and labels in
eval/data/<shoot_id>.labels.json. Nothing is modified; photos are only read.
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import cull          # noqa: E402  (the app's loaders + EXTENSIONS)
import scoring       # noqa: E402
import dataset       # noqa: E402
import metrics       # noqa: E402
from dataset import KEEP, CULL, TRAIN, TEST  # noqa: E402


def score_shoot(shoot_id, photos_dir=None):
    """Blur score per labelled photo in a shoot. Returns {filename: blur}.

    Only photos that both exist on disk and carry a label are scored - the
    comparison needs both. A photo that fails to load is dropped with a note
    rather than silently counted as a cull.
    """
    folder = Path(photos_dir or dataset.PHOTOS_DIR) / shoot_id
    shoot = dataset.load_shoot(shoot_id)
    scores, missing, failed = {}, [], []
    for name in shoot.labels:
        path = folder / name
        if not path.is_file():
            missing.append(name)
            continue
        result = scoring.score_photo(path)
        if not result.ok:
            failed.append((name, result.load_error))
            continue
        scores[name] = result.blur
    return shoot, scores, missing, failed


def predictions_at(scores, threshold):
    """Turn blur scores into keep/cull verdicts at a threshold.

    scoring.decide returns keep/reject (the app's own words); the evaluation
    speaks keep/cull, so reject maps to cull here - a rejected photo is one the
    tool suggests culling.
    """
    out = {}
    for name, blur in scores.items():
        out[name] = KEEP if scoring.decide(blur, threshold) == "keep" else CULL
    return out


def best_threshold(shoots_scores, metric="f1_cull"):
    """The threshold that maximises `metric` over the given (shoot, scores).

    Candidates are the distinct scores themselves (plus a nudge below each), so
    every achievable keep/cull split is considered without scanning a grid.
    Returns (threshold, best_metric_value).
    """
    all_scores = []
    for shoot, scores in shoots_scores:
        all_scores.extend(scores.values())
    if not all_scores:
        return cull.DEFAULT_THRESHOLD, 0.0

    candidates = {0.0}
    for s in all_scores:
        candidates.add(s)
        candidates.add(s + 1e-6)     # just above a score -> that photo flips

    fn = metrics._METRIC_FNS[metric]
    best_t, best_v = cull.DEFAULT_THRESHOLD, -1.0
    for t in sorted(candidates):
        y_true, y_pred = [], []
        for shoot, scores in shoots_scores:
            preds = predictions_at(scores, t)
            yt, yp = dataset.paired_labels(shoot, preds)
            y_true.extend(yt)
            y_pred.extend(yp)
        if not y_true:
            continue
        value = fn(metrics.confusion(y_true, y_pred))
        if value > best_v:
            best_v, best_t = value, t
    return best_t, round(best_v, 4)


def evaluate(train_ids, test_ids, fixed_threshold=None, photos_dir=None):
    """Tune on train, report on test. Returns a result dict ready to print."""
    train = [score_shoot(sid, photos_dir)[:2] for sid in train_ids]
    test_full = [score_shoot(sid, photos_dir) for sid in test_ids]

    if fixed_threshold is not None:
        threshold, tuned_f1 = float(fixed_threshold), None
        tuned_on = "fixed"
    elif train:
        threshold, tuned_f1 = best_threshold(train)
        tuned_on = f"{len(train_ids)} train shoot(s): {', '.join(train_ids)}"
    else:
        threshold, tuned_f1 = cull.DEFAULT_THRESHOLD, None
        tuned_on = "default (no train shoots)"

    y_true, y_pred, per_shoot, notes = [], [], [], []
    for shoot, scores, missing, failed in test_full:
        preds = predictions_at(scores, threshold)
        yt, yp = dataset.paired_labels(shoot, preds)
        y_true.extend(yt)
        y_pred.extend(yp)
        per_shoot.append({"shoot_id": shoot.shoot_id,
                          "summary": metrics.summary(yt, yp) if yt else None})
        for name in missing:
            notes.append(f"{shoot.shoot_id}/{name}: labelled but not on disk")
        for name, why in failed:
            notes.append(f"{shoot.shoot_id}/{name}: could not score ({why})")

    return {
        "threshold": round(threshold, 4),
        "tuned_on": tuned_on,
        "tuned_f1": tuned_f1,
        "test_shoots": test_ids,
        "overall": metrics.summary(y_true, y_pred) if y_true else None,
        "per_shoot": per_shoot,
        "notes": notes,
    }


def _print_summary(s, label):
    if not s:
        print(f"  {label}: no comparable photos")
        return
    print(f"  {label}: n={s['n']}  "
          f"P(cull)={s['precision_cull']}  R(cull)={s['recall_cull']}  "
          f"F1={s['f1_cull']}  acc={s['accuracy']}")
    print(f"      keepers destroyed {s['keepers_destroyed']}/{s['keepers_total']}, "
          f"culls found {s['culls_found']}/{s['culls_total']}  "
          f"(tp={s['confusion']['tp']} fp={s['confusion']['fp']} "
          f"fn={s['confusion']['fn']} tn={s['confusion']['tn']})")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--shoot", action="append", default=None,
                        help="limit to this shoot id (repeatable); default: all")
    parser.add_argument("--threshold", type=float, default=None,
                        help="pin the threshold instead of tuning on train")
    parser.add_argument("--self", dest="self_eval", action="store_true",
                        help="tune and report on the SAME shoots (optimistic)")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the full result as JSON")
    args = parser.parse_args(argv)

    available = dataset.list_shoots()
    if not available:
        raise SystemExit(
            f"No label files in {dataset.DATA_DIR}. Label a shoot first with "
            f"the labelling tool (eval/label_tool).")

    chosen = args.shoot or available
    unknown = [s for s in chosen if s not in available]
    if unknown:
        raise SystemExit(f"No labels for: {', '.join(unknown)}. "
                         f"Have: {', '.join(available)}")

    shoots = {sid: dataset.load_shoot(sid) for sid in chosen}
    if args.self_eval or args.threshold is not None:
        train_ids, test_ids = ([] if args.threshold is not None else chosen), chosen
    else:
        train_ids = [s for s in chosen if shoots[s].split == TRAIN]
        test_ids = [s for s in chosen if shoots[s].split == TEST]
        if not test_ids:
            raise SystemExit(
                "No test shoots among the chosen set. Mark at least one shoot's "
                "split as 'test', or pass --self to evaluate on one shoot "
                "(optimistic), or --threshold to pin a value.")

    result = evaluate(train_ids, test_ids, fixed_threshold=args.threshold)

    if args.as_json:
        print(json.dumps(result, indent=2))
        return 0

    print(f"Classical baseline accuracy")
    print(f"Threshold {result['threshold']} (tuned on {result['tuned_on']}"
          + (f", train F1 {result['tuned_f1']}" if result['tuned_f1'] is not None else "")
          + ")")
    print(f"Reported on test: {', '.join(result['test_shoots'])}\n")
    _print_summary(result["overall"], "overall")
    if len(result["per_shoot"]) > 1:
        print()
        for ps in result["per_shoot"]:
            _print_summary(ps["summary"], ps["shoot_id"])
    if result["notes"]:
        print("\nNotes:")
        for note in result["notes"]:
            print(f"  - {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

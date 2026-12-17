#!/usr/bin/env python3
"""Run scorers on held-out shoots and compare them, honestly.

This is the experiment the thesis reports: classical vs ML vs fused on shoots
the tuning never saw, each threshold tuned on train and reported on test, with
a paired bootstrap confidence interval on every difference from the classical
baseline. If a scorer does not beat classical on held-out data, the table says
so - that is a real result, not a failure of the harness.

    .venv/bin/python eval/run_experiment.py                  # all registered scorers
    .venv/bin/python eval/run_experiment.py --scorer classical --scorer subject
    .venv/bin/python eval/run_experiment.py --csv bench/results/experiment.csv

Each scorer is run over every labelled photo once. Verdicts come from one
threshold per scorer, chosen to maximise F1 on the train shoots and applied to
the test shoots - the same rule score_baseline.py uses, so the classical number
here matches the Phase 1 baseline exactly. Per model it records file size, load
time and per-photo latency. Failure cases are reported as FILENAMES ONLY (no
image data leaves the machine, and none is committed).

Scorers live in ml/; this file only orchestrates. It needs requirements-ml.txt
installed, and photos in eval/photos/<shoot_id>/ with labels in eval/data/.
"""

from __future__ import annotations

import argparse
import csv
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import dataset       # noqa: E402
import metrics       # noqa: E402
from dataset import KEEP, CULL, TRAIN, TEST  # noqa: E402


def available_scorers():
    """Build the scorers the experiment can run, by name.

    Imported lazily and defensively: the classical scorer needs nothing extra,
    so it is always available; an ML scorer that needs onnxruntime or a missing
    model is skipped with a note rather than crashing the whole run.
    """
    scorers = {}
    notes = []
    try:
        from ml.scorer import ClassicalScorer
        scorers["classical"] = ClassicalScorer()
    except Exception as exc:                       # pragma: no cover - defensive
        notes.append(f"classical scorer unavailable: {exc}")

    # Candidates register here as they are added (Phase 2, one at a time). Each
    # is wrapped so a missing dependency or model file is a skip, not a crash.
    for name, factory in _candidate_factories().items():
        try:
            scorers[name] = factory()
        except Exception as exc:
            notes.append(f"scorer {name!r} unavailable: {exc}")
    return scorers, notes


def _candidate_factories():
    """Name -> zero-arg factory, for ML candidates added in later changes.

    Empty until a candidate lands. Keeping it here means adding a candidate is
    one entry, and the harness need not change.
    """
    factories = {}
    # Candidate 1: subject-aware sharpness (U^2-Net subject region). Imported
    # inside the try in available_scorers(), so a missing onnxruntime or a
    # missing model file is a skip with a note, not a crash.
    from ml.subject_sharpness import SubjectSharpnessScorer
    factories["subject"] = SubjectSharpnessScorer
    return factories


def score_all(scorer, shoot_ids, photos_dir=None):
    """Run one scorer over every labelled, on-disk photo in the given shoots.

    Returns {shoot_id: {"shoot": Shoot, "quality": {name: float},
                        "latency_ms": [...], "missing": [...], "failed": [...]}}.
    """
    out = {}
    photos_root = Path(photos_dir or dataset.PHOTOS_DIR)
    for sid in shoot_ids:
        shoot = dataset.load_shoot(sid)
        folder = photos_root / sid
        quality, latency, missing, failed = {}, [], [], []
        for name in shoot.labels:
            path = folder / name
            if not path.is_file():
                missing.append(name)
                continue
            result = scorer.score(path, photo_name=name)
            latency.append(result.elapsed_ms)
            if not result.ok:
                failed.append((name, result.load_error))
                continue
            quality[name] = result.quality
        out[sid] = {"shoot": shoot, "quality": quality, "latency_ms": latency,
                    "missing": missing, "failed": failed}
    return out


def _predict(quality, threshold):
    return {name: (KEEP if q >= threshold else CULL) for name, q in quality.items()}


def _best_threshold(train_scored, metric="f1_cull"):
    """Threshold maximising `metric` over the train shoots' quality scores."""
    all_q = [q for s in train_scored.values() for q in s["quality"].values()]
    if not all_q:
        import cull
        return cull.DEFAULT_THRESHOLD, None
    candidates = {0.0}
    for q in all_q:
        candidates.add(q)
        candidates.add(q + 1e-6)
    fn = metrics._METRIC_FNS[metric]
    best_t, best_v = 0.0, -1.0
    for t in sorted(candidates):
        yt, yp = [], []
        for s in train_scored.values():
            preds = _predict(s["quality"], t)
            a, b = dataset.paired_labels(s["shoot"], preds)
            yt.extend(a)
            yp.extend(b)
        if not yt:
            continue
        v = fn(metrics.confusion(yt, yp))
        if v > best_v:
            best_v, best_t = v, t
    return best_t, round(best_v, 4)


def _test_labels_and_preds(test_scored, threshold):
    """Flatten the test shoots into aligned (y_true, y_pred) and failure names."""
    y_true, y_pred, failures = [], [], []
    for s in test_scored.values():
        preds = _predict(s["quality"], threshold)
        a, b = dataset.paired_labels(s["shoot"], preds)
        y_true.extend(a)
        y_pred.extend(b)
        # Failure cases for the report: where this scorer disagreed with the
        # human. Filenames only.
        for name in sorted(s["quality"]):
            truth = s["shoot"].verdict(name)
            guess = preds[name]
            if truth and truth != guess:
                failures.append(f"{s['shoot'].shoot_id}/{name} "
                                f"(human {truth}, scorer {guess})")
    return y_true, y_pred, failures


def run(scorers, train_ids, test_ids, photos_dir=None, bootstrap_iters=2000):
    """Run every scorer, tune on train, report on test, compare to classical."""
    results = {}
    # Keep each scorer's test predictions aligned by photo, so the paired
    # bootstrap compares two scorers on exactly the same photos.
    aligned = {}       # scorer name -> {photo_key: "keep"/"cull"}
    truth_by_key = {}

    for name, scorer in scorers.items():
        train_scored = score_all(scorer, train_ids, photos_dir) if train_ids else {}
        test_scored = score_all(scorer, test_ids, photos_dir)

        if train_scored:
            threshold, train_f1 = _best_threshold(train_scored)
            tuned_on = f"train: {', '.join(train_ids)}"
        else:
            import cull
            threshold, train_f1 = cull.DEFAULT_THRESHOLD, None
            tuned_on = "default (no train shoots)"

        y_true, y_pred, failures = _test_labels_and_preds(test_scored, threshold)
        summary = metrics.summary(y_true, y_pred) if y_true else None

        latency = [ms for s in test_scored.values() for ms in s["latency_ms"]]
        results[name] = {
            "threshold": round(threshold, 4),
            "tuned_on": tuned_on,
            "train_f1": train_f1,
            "summary": summary,
            "failures": failures,
            "latency_ms": _latency_stats(latency),
            "model": _model_info(scorer),
        }

        # Record aligned per-photo predictions for the bootstrap.
        per_key = {}
        for s in test_scored.values():
            preds = _predict(s["quality"], threshold)
            for photo, verdict in preds.items():
                key = f"{s['shoot'].shoot_id}/{photo}"
                per_key[key] = verdict
                truth_by_key.setdefault(key, s["shoot"].verdict(photo))
        aligned[name] = per_key

    # Paired bootstrap vs classical, on photos both scored.
    if "classical" in aligned:
        for name in results:
            if name == "classical":
                results[name]["vs_classical"] = None
                continue
            results[name]["vs_classical"] = _compare(
                name, "classical", aligned, truth_by_key, bootstrap_iters)
    return results


def _compare(name_b, name_a, aligned, truth_by_key, iters):
    """Paired bootstrap of F1(cull): scorer `name_b` minus `name_a`."""
    keys = sorted(set(aligned[name_a]) & set(aligned[name_b]) & set(truth_by_key))
    keys = [k for k in keys if truth_by_key[k] in (KEEP, CULL)]
    if not keys:
        return None
    y_true = [truth_by_key[k] for k in keys]
    pred_a = [aligned[name_a][k] for k in keys]
    pred_b = [aligned[name_b][k] for k in keys]
    return metrics.paired_bootstrap(y_true, pred_a, pred_b,
                                    metric="f1_cull", iterations=iters)


def _latency_stats(latency):
    if not latency:
        return None
    ordered = sorted(latency)
    def pct(p):
        k = max(0, min(len(ordered) - 1, round(p / 100 * len(ordered) + 0.5) - 1))
        return round(ordered[k], 2)
    return {"mean": round(statistics.fmean(latency), 2),
            "p50": pct(50), "p95": pct(95), "n": len(latency)}


def _model_info(scorer):
    """File size and load time, if the scorer exposes an ONNX model."""
    model = getattr(scorer, "model", None)
    if model is None:
        return None
    return {"file_size_bytes": getattr(model, "file_size_bytes", 0),
            "load_ms": round(getattr(model, "load_ms", 0.0), 2)}


# --------------------------------------------------------------------- output

def print_table(results):
    print("\nHeld-out comparison (positive class = cull)\n")
    header = (f"{'scorer':14} {'thr':>8} {'P':>6} {'R':>6} {'F1':>6} "
              f"{'acc':>6} {'kept✗':>6} {'cull✓':>6} {'vs classical F1 (95% CI)':>26}")
    print(header)
    print("-" * len(header))
    for name, r in results.items():
        s = r["summary"]
        if not s:
            print(f"{name:14} {'(no comparable test photos)'}")
            continue
        vs = r.get("vs_classical")
        if vs is None:
            vs_text = "-" if name == "classical" else "(no overlap)"
        else:
            sig = "*" if vs["significant"] else " "
            vs_text = f"{vs['observed_diff']:+.3f} [{vs['ci_low']:+.3f},{vs['ci_high']:+.3f}]{sig}"
        print(f"{name:14} {r['threshold']:>8.3g} {s['precision_cull']:>6.3f} "
              f"{s['recall_cull']:>6.3f} {s['f1_cull']:>6.3f} {s['accuracy']:>6.3f} "
              f"{s['keepers_destroyed']:>6} {s['culls_found']:>6} {vs_text:>26}")
    print("\n* = 95% CI excludes zero (difference from classical is unlikely to be noise)")
    print("kept✗ = keepers destroyed, cull✓ = culls found")


def write_csv(results, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["scorer", "threshold", "n", "precision_cull", "recall_cull",
                         "f1_cull", "accuracy", "keepers_destroyed", "culls_found",
                         "latency_mean_ms", "latency_p95_ms", "model_size_bytes",
                         "vs_classical_diff", "vs_classical_ci_low",
                         "vs_classical_ci_high", "vs_classical_significant"])
        for name, r in results.items():
            s = r["summary"] or {}
            lat = r["latency_ms"] or {}
            model = r["model"] or {}
            vs = r.get("vs_classical") or {}
            writer.writerow([
                name, r["threshold"], s.get("n", 0),
                s.get("precision_cull", ""), s.get("recall_cull", ""),
                s.get("f1_cull", ""), s.get("accuracy", ""),
                s.get("keepers_destroyed", ""), s.get("culls_found", ""),
                lat.get("mean", ""), lat.get("p95", ""), model.get("file_size_bytes", ""),
                vs.get("observed_diff", ""), vs.get("ci_low", ""),
                vs.get("ci_high", ""), vs.get("significant", ""),
            ])
    return path


def print_failures(results, limit=10):
    print("\nFailure cases (filenames only):")
    for name, r in results.items():
        fails = r["failures"]
        if not fails:
            continue
        print(f"  {name}: {len(fails)} disagreement(s) with the human")
        for line in fails[:limit]:
            print(f"    - {line}")
        if len(fails) > limit:
            print(f"    ... and {len(fails) - limit} more")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scorer", action="append", default=None,
                        help="limit to these scorer names (repeatable)")
    parser.add_argument("--csv", default=None, help="also write the table as CSV")
    parser.add_argument("--iters", type=int, default=2000,
                        help="bootstrap resamples (default 2000)")
    args = parser.parse_args(argv)

    shoots = dataset.list_shoots()
    if not shoots:
        raise SystemExit(f"No labelled shoots in {dataset.DATA_DIR}. Label some "
                         f"with eval/label_tool first.")
    train_ids = [s for s in shoots if dataset.load_shoot(s).split == TRAIN]
    test_ids = [s for s in shoots if dataset.load_shoot(s).split == TEST]
    if not test_ids:
        raise SystemExit("No test shoots. Mark at least one shoot's split as "
                         "'test' so results are reported on held-out data.")

    scorers, notes = available_scorers()
    if args.scorer:
        scorers = {n: s for n, s in scorers.items() if n in args.scorer}
        if not scorers:
            raise SystemExit(f"None of {args.scorer} are available. "
                             f"Have: {', '.join(available_scorers()[0])}")
    for note in notes:
        print(f"note: {note}")

    print(f"Train shoots: {', '.join(train_ids) or '(none)'}")
    print(f"Test shoots:  {', '.join(test_ids)}")
    print(f"Scorers:      {', '.join(scorers)}")

    results = run(scorers, train_ids, test_ids, bootstrap_iters=args.iters)
    print_table(results)
    print_failures(results)
    if args.csv:
        print(f"\nWrote {write_csv(results, args.csv)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

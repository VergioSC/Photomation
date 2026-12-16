#!/usr/bin/env python3
"""How good is a cull? The numbers, defined once, honestly.

Culling is framed as detecting the CULL class: a photo the photographer would
bin. So "positive" means cull throughout. Precision, recall and F1 are reported
for that class. But a single F1 hides the asymmetry that matters to a
photographer, so two plain-language numbers are reported on their own:

  keepers destroyed - keepers the scorer wrongly culled. The expensive error:
                      a photo the photographer wanted, gone. (A false positive
                      against their keepers.)
  culls found       - genuine culls the scorer caught. The work it saved.
                      (Recall on the cull class.)

When two scorers are compared on the SAME photos, the difference in a metric is
reported with a paired bootstrap 95% confidence interval. Paired because both
scorers saw the same photos, so resampling the photos (not each scorer
separately) is what accounts for the shared difficulty of the set. A difference
is only worth claiming when its interval does not straddle zero.

Everything here is a pure function of its inputs. Labels are the strings
"keep" and "cull" (eval/dataset.py). No files, no globals, no plotting.
"""

import random
from dataclasses import dataclass

KEEP = "keep"
CULL = "cull"


@dataclass(frozen=True)
class Confusion:
    """Counts with CULL as the positive class.

    tp: cull correctly called cull        fp: keep wrongly called cull
    fn: cull wrongly called keep          tn: keep correctly called keep
    """

    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0

    @property
    def total(self):
        return self.tp + self.fp + self.fn + self.tn

    # The two numbers a photographer actually feels.
    @property
    def keepers_destroyed(self):
        """Keepers the scorer wrongly culled. = fp."""
        return self.fp

    @property
    def culls_found(self):
        """Genuine culls the scorer caught. = tp."""
        return self.tp

    @property
    def keepers_total(self):
        return self.tn + self.fp

    @property
    def culls_total(self):
        return self.tp + self.fn


def confusion(y_true, y_pred):
    """Build a Confusion from two equal-length label lists (cull = positive)."""
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must be the same length")
    tp = fp = fn = tn = 0
    for truth, guess in zip(y_true, y_pred):
        if truth == CULL and guess == CULL:
            tp += 1
        elif truth == KEEP and guess == CULL:
            fp += 1
        elif truth == CULL and guess == KEEP:
            fn += 1
        elif truth == KEEP and guess == KEEP:
            tn += 1
        else:
            raise ValueError(f"labels must be {KEEP!r} or {CULL!r}, "
                             f"got {truth!r}/{guess!r}")
    return Confusion(tp=tp, fp=fp, fn=fn, tn=tn)


def _safe_div(n, d):
    return n / d if d else 0.0


def precision(c):
    """Of the photos called cull, the share that really were. Spares keepers."""
    return _safe_div(c.tp, c.tp + c.fp)


def recall(c):
    """Of the real culls, the share found. = culls_found / culls_total."""
    return _safe_div(c.tp, c.tp + c.fn)


def f1(c):
    p, r = precision(c), recall(c)
    return _safe_div(2 * p * r, p + r)


def accuracy(c):
    return _safe_div(c.tp + c.tn, c.total)


def summary(y_true, y_pred):
    """Every headline number for one scorer on one labelled set."""
    c = confusion(y_true, y_pred)
    return {
        "n": c.total,
        "precision_cull": round(precision(c), 4),
        "recall_cull": round(recall(c), 4),
        "f1_cull": round(f1(c), 4),
        "accuracy": round(accuracy(c), 4),
        "keepers_destroyed": c.keepers_destroyed,
        "keepers_total": c.keepers_total,
        "culls_found": c.culls_found,
        "culls_total": c.culls_total,
        "confusion": {"tp": c.tp, "fp": c.fp, "fn": c.fn, "tn": c.tn},
    }


# Metrics available to the paired comparison, each a function of a Confusion.
_METRIC_FNS = {
    "precision_cull": precision,
    "recall_cull": recall,
    "f1_cull": f1,
    "accuracy": accuracy,
}


def paired_bootstrap(y_true, pred_a, pred_b, metric="f1_cull",
                     iterations=2000, confidence=0.95, seed=0):
    """Compare two scorers on the SAME photos: the difference, with a CI.

    Resamples the photos (with replacement) `iterations` times. On each
    resample it recomputes the metric for both scorers on that resample and
    takes B minus A, so the two scorers always see the same resampled photos -
    that is what "paired" means and why it accounts for the set's own
    difficulty. Returns the observed difference and a percentile interval.

    A positive difference means scorer B scored higher on the metric. The
    difference is worth claiming only when the interval excludes zero.
    """
    if metric not in _METRIC_FNS:
        raise ValueError(f"unknown metric {metric!r}; one of {sorted(_METRIC_FNS)}")
    n = len(y_true)
    if not (n == len(pred_a) == len(pred_b)):
        raise ValueError("all three label lists must be the same length")
    if n == 0:
        raise ValueError("nothing to compare: empty label lists")

    fn = _METRIC_FNS[metric]

    def metric_on(indices, pred):
        yt = [y_true[i] for i in indices]
        yp = [pred[i] for i in indices]
        return fn(confusion(yt, yp))

    whole = list(range(n))
    observed = metric_on(whole, pred_b) - metric_on(whole, pred_a)

    rng = random.Random(seed)
    diffs = []
    for _ in range(iterations):
        sample = [rng.randrange(n) for _ in range(n)]
        diffs.append(metric_on(sample, pred_b) - metric_on(sample, pred_a))
    diffs.sort()

    tail = (1 - confidence) / 2
    lo = diffs[max(0, int(tail * iterations))]
    hi = diffs[min(iterations - 1, int((1 - tail) * iterations))]
    return {
        "metric": metric,
        "observed_diff": round(observed, 4),       # B - A
        "ci_low": round(lo, 4),
        "ci_high": round(hi, 4),
        "confidence": confidence,
        "iterations": iterations,
        "significant": (lo > 0) or (hi < 0),        # interval excludes zero
    }

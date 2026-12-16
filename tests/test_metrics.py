#!/usr/bin/env python3
"""Checks for the evaluation metrics, with synthetic data whose answers are
known by hand.
Run: .venv/bin/python tests/test_metrics.py"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

import metrics  # noqa: E402
from metrics import (confusion, precision, recall, f1, accuracy, summary,  # noqa: E402
                     paired_bootstrap, KEEP, CULL)


def test_confusion_counts_with_cull_as_positive():
    # truth / guess, cull = positive
    y_true = [CULL, CULL, KEEP, KEEP, CULL, KEEP]
    y_pred = [CULL, KEEP, CULL, KEEP, CULL, KEEP]
    c = confusion(y_true, y_pred)
    assert (c.tp, c.fp, c.fn, c.tn) == (2, 1, 1, 2), (c.tp, c.fp, c.fn, c.tn)
    assert c.total == 6


def test_precision_recall_f1_are_the_textbook_values():
    """tp=2, fp=1, fn=1 -> precision 2/3, recall 2/3, f1 2/3."""
    c = confusion([CULL, CULL, KEEP, CULL], [CULL, CULL, CULL, KEEP])
    # tp=2 (two culls called cull), fp=1 (keep called cull), fn=1 (cull called keep)
    assert c.tp == 2 and c.fp == 1 and c.fn == 1
    assert abs(precision(c) - 2 / 3) < 1e-9
    assert abs(recall(c) - 2 / 3) < 1e-9
    assert abs(f1(c) - 2 / 3) < 1e-9


def test_keepers_destroyed_and_culls_found_are_reported_separately():
    """The two numbers a photographer feels: keepers destroyed is fp, culls
    found is tp. A single F1 hides which error dominates."""
    y_true = [KEEP, KEEP, KEEP, CULL, CULL]
    y_pred = [CULL, KEEP, KEEP, CULL, KEEP]   # one keeper culled, one cull found
    c = confusion(y_true, y_pred)
    assert c.keepers_destroyed == 1, "one keeper was wrongly culled"
    assert c.culls_found == 1, "one real cull was caught"
    assert c.keepers_total == 3 and c.culls_total == 2


def test_a_perfect_scorer_scores_one_everywhere():
    y = [KEEP, CULL, KEEP, CULL]
    c = confusion(y, y)
    assert precision(c) == 1.0 and recall(c) == 1.0 and f1(c) == 1.0
    assert accuracy(c) == 1.0
    assert c.keepers_destroyed == 0


def test_metrics_do_not_divide_by_zero():
    """A scorer that calls everything keep culls nothing: precision and recall
    for the cull class are defined as 0, not a crash."""
    c = confusion([KEEP, KEEP], [KEEP, KEEP])      # no positives at all
    assert precision(c) == 0.0 and recall(c) == 0.0 and f1(c) == 0.0


def test_summary_has_every_headline_number():
    s = summary([CULL, KEEP, CULL, KEEP], [CULL, KEEP, KEEP, KEEP])
    for key in ("precision_cull", "recall_cull", "f1_cull", "accuracy",
                "keepers_destroyed", "culls_found", "confusion", "n"):
        assert key in s, f"summary is missing {key}"
    assert s["n"] == 4


def test_confusion_rejects_a_bad_label():
    try:
        confusion([CULL], ["maybe"])
    except ValueError:
        return
    assert False, "an unknown label should have been rejected"


def test_confusion_rejects_mismatched_lengths():
    try:
        confusion([CULL, KEEP], [CULL])
    except ValueError:
        return
    assert False, "mismatched lengths should have been rejected"


# ---------------------------------------------------------- paired bootstrap

def test_bootstrap_sees_a_real_difference():
    """B is clearly better than A, so the difference is positive and the
    interval sits above zero."""
    n = 80
    y_true = [CULL if i % 2 == 0 else KEEP for i in range(n)]
    pred_a = [KEEP] * n                      # A culls nothing: useless
    pred_b = list(y_true)                    # B is perfect
    out = paired_bootstrap(y_true, pred_a, pred_b, metric="f1_cull", seed=1)
    assert out["observed_diff"] > 0, out
    assert out["ci_low"] > 0, f"interval should exclude zero: {out}"
    assert out["significant"] is True


def test_bootstrap_finds_no_difference_between_identical_scorers():
    """Two scorers that agree on every photo differ by exactly zero, and the
    interval should contain zero (not be called significant)."""
    n = 60
    y_true = [CULL if i % 3 else KEEP for i in range(n)]
    pred = [CULL if i % 2 else KEEP for i in range(n)]   # same guesses for both
    out = paired_bootstrap(y_true, pred, pred, metric="f1_cull", seed=2)
    assert out["observed_diff"] == 0.0, out
    assert out["ci_low"] <= 0 <= out["ci_high"], out
    assert out["significant"] is False


def test_bootstrap_sign_is_b_minus_a():
    """A positive difference means B scored higher. Swapping the two flips it."""
    n = 40
    y_true = [CULL if i % 2 == 0 else KEEP for i in range(n)]
    good = list(y_true)
    bad = [KEEP] * n
    ab = paired_bootstrap(y_true, bad, good, seed=3)["observed_diff"]     # B good
    ba = paired_bootstrap(y_true, good, bad, seed=3)["observed_diff"]     # B bad
    assert ab > 0 and ba < 0 and abs(ab + ba) < 1e-9, (ab, ba)


def test_bootstrap_is_reproducible_with_a_seed():
    n = 50
    y_true = [CULL if i % 2 else KEEP for i in range(n)]
    a = [CULL] * n
    b = list(y_true)
    first = paired_bootstrap(y_true, a, b, seed=7)
    second = paired_bootstrap(y_true, a, b, seed=7)
    assert first == second, "same seed should give the same interval"


def test_bootstrap_rejects_empty_input():
    try:
        paired_bootstrap([], [], [])
    except ValueError:
        return
    assert False, "empty input should have been rejected"


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"  PASS  {name}")
        except AssertionError as exc:
            failures += 1
            print(f"  FAIL  {name}: {exc}")
    print(f"\n{failures} failure(s)")
    sys.exit(1 if failures else 0)

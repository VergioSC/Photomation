#!/usr/bin/env python3
"""Measure the single-process pipeline over a folder. This is the thesis baseline.

Everything the cloud pipeline is later compared against starts here: how long
the current app takes to score a shoot on one machine, in one process, with no
queue and no workers. It runs the real scoring path - scoring.score_photo, the
same call /api/scan makes - over every photo in a folder, and writes one JSON
record to bench/results/baseline-<date>.json.

    .venv/bin/python bench/local_baseline.py --folder path/to/shoot
    .venv/bin/python bench/local_baseline.py --folder path/to/shoot --label kl-wedding
    .venv/bin/python bench/local_baseline.py --folder path/to/shoot --out somewhere.json

The record carries enough to reproduce and to compare: total wall time,
per-photo time (mean / p50 / p95), peak memory, CPU count, photo count, the git
SHA of the code that produced it, and the Python version. It measures scoring
only - decode plus the three measurements - which is the work a cloud worker
also does; it deliberately does not copy files, because the baseline is the
computation, not the disk shuffling.

No photos are modified. The folder is only read.
"""

import argparse
import json
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

import cull        # noqa: E402
import scoring     # noqa: E402

RESULTS_DIR = HERE / "results"


def git_sha():
    """The commit the measured code is at, or 'unknown' outside a checkout."""
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5)
        sha = out.stdout.strip()
        if out.returncode == 0 and sha:
            dirty = subprocess.run(
                ["git", "-C", str(ROOT), "status", "--porcelain"],
                capture_output=True, text=True, timeout=5).stdout.strip()
            return sha + ("-dirty" if dirty else "")
    except Exception:
        pass
    return "unknown"


def peak_rss_mb():
    """Peak resident set size in MB, where the platform reports it.

    resource.ru_maxrss is kilobytes on Linux and bytes on macOS. tracemalloc
    (measured separately) is the portable number; this is the whole-process
    figure for context, and is simply omitted where resource is unavailable.
    """
    try:
        import resource
    except ImportError:
        return None
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # ru_maxrss is bytes on macOS, kilobytes on Linux. Normalise to MB.
    mb = raw / (1024 * 1024) if sys.platform == "darwin" else raw / 1024
    return round(mb, 1)


def run(folder, cpu_count=None):
    """Score every photo in `folder` once, timing each. Returns the raw record."""
    photos = cull.find_photos(folder)
    if not photos:
        raise SystemExit(
            f"No supported photos in {folder}. "
            f"Supported: {', '.join(sorted(cull.EXTENSIONS))}")

    per_photo_ms = []
    scored = skipped = 0

    tracemalloc.start()
    wall_start = time.perf_counter()
    for path in photos:
        result = scoring.score_photo(path)
        per_photo_ms.append(result.elapsed_ms)
        if result.ok:
            scored += 1
        else:
            skipped += 1
    total_s = time.perf_counter() - wall_start
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    ordered = sorted(per_photo_ms)

    def pct(p):
        if not ordered:
            return 0.0
        # Nearest-rank: the smallest value at or above the p-th percentile.
        k = max(0, min(len(ordered) - 1, round(p / 100 * len(ordered) + 0.5) - 1))
        return round(ordered[k], 2)

    return {
        "label": None,
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": cpu_count,
        "folder": str(Path(folder).resolve()),
        "photo_count": len(photos),
        "scored": scored,
        "skipped": skipped,
        "total_seconds": round(total_s, 3),
        "photos_per_minute": round(len(photos) / total_s * 60, 1) if total_s else None,
        "per_photo_ms": {
            "mean": round(statistics.fmean(per_photo_ms), 2) if per_photo_ms else 0.0,
            "p50": pct(50),
            "p95": pct(95),
            "min": round(min(per_photo_ms), 2) if per_photo_ms else 0.0,
            "max": round(max(per_photo_ms), 2) if per_photo_ms else 0.0,
        },
        "peak_traced_mb": round(peak_bytes / (1024 * 1024), 1),
        "peak_rss_mb": peak_rss_mb(),
    }


def main(argv=None):
    import os

    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", required=True,
                        help="folder of photos to score (read only)")
    parser.add_argument("--label", default=None,
                        help="a name for this run, e.g. the shoot it is")
    parser.add_argument("--out", default=None,
                        help="where to write the JSON (default: "
                             "bench/results/baseline-<date>.json)")
    args = parser.parse_args(argv)

    folder = Path(args.folder).expanduser()
    if not folder.is_dir():
        raise SystemExit(f"Not a folder: {folder}")

    record = run(folder, cpu_count=os.cpu_count())
    record["label"] = args.label

    if args.out:
        out_path = Path(args.out).expanduser()
    else:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        out_path = RESULTS_DIR / f"baseline-{date.today().isoformat()}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    pp = record["per_photo_ms"]
    print(f"Scored {record['scored']} photo(s)"
          + (f", skipped {record['skipped']}" if record['skipped'] else "")
          + f" in {record['total_seconds']}s "
          f"({record['photos_per_minute']}/min) on {record['cpu_count']} CPUs")
    print(f"Per photo: mean {pp['mean']}ms, p50 {pp['p50']}ms, p95 {pp['p95']}ms")
    print(f"Peak traced memory: {record['peak_traced_mb']}MB"
          + (f", peak RSS {record['peak_rss_mb']}MB" if record['peak_rss_mb'] else ""))
    print(f"git {record['git_sha']}, Python {record['python']}")
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

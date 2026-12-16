# 0001 — Extract a pure scoring core (`scoring.py`)

- Status: accepted
- Date: 2026-12-16
- Phase: 0 (baseline and refactor)

## Context

The classical scoring logic (`blur_score_of`, `signature_of`, `exposure_of`)
and the burst-grouping rule were spread across two places: the measurements
lived in `cull.py`, called inline by `cull.main()` and by `app.py`'s
`/api/scan`; the burst grouping lived only in the browser
(`static/js/dashboard.js`, `findBursts`). There was no single, importable,
side-effect-free function that takes one photo and returns its measurements.

Phase 3 runs this scoring in a cloud worker: one process, one photo, many
copies at once. That needs a function with no module globals, no filesystem
side effects, and its own error handling (one poison object must not kill the
worker). The FYP brief's Phase 0 asks specifically for `score_photo(source) ->
PhotoScore`, a `decide(score, threshold)`, and a pure `group_bursts(scores)`.

## Options

1. **Add the pure functions inside `cull.py`.** Fewest files. But `cull.py`
   already mixes the CLI, the image loaders, and the measurements; adding the
   worker-facing shape there makes an already-broad module broader, and a
   cloud worker would import the CLI's `argv` handling and `shutil` copying it
   never uses.
2. **New `scoring.py` that reuses `cull`'s measurement functions.**
   (chosen) One new module holds the worker-facing shape — `PhotoScore`,
   `score_photo`, `decide`, `group_bursts` — and calls `cull.blur_score_of`
   etc. for the actual maths, so there is still exactly one implementation of
   each measurement. `cull.py` is left untouched, so its CLI and every existing
   import keep working unchanged.
3. **Rewrite the measurements into `scoring.py` and have `cull.py` import
   them back.** Cleaner final layering, but it moves working code for no
   behavioural gain and risks a drift the regression tests would then have to
   catch after the fact. Rejected under the "don't rewrite code that works"
   rule.

## Decision

Option 2. `scoring.py` is a thin, pure layer over `cull.py`'s existing
measurements:

- `PhotoScore` is a frozen dataclass: `name`, `width`, `height`, `blur`,
  `signature` (int), `black`, `blown`, `decode`, `load_error`, `elapsed_ms`.
- `score_photo(source, name=None)` accepts a path **or** raw bytes, never
  raises (a bad file returns a `PhotoScore` with `load_error` set), times
  itself, and writes nothing to disk.
- `decide(score, threshold)` reproduces the CLI rule exactly: keep when
  `blur >= threshold`; a photo that failed to load is a reject.
- `group_bursts(scores)` reproduces the browser's `findBursts()` exactly:
  consecutive frames within `BURST_BITS` (10) of the *previous* frame, a run
  of more than one is a burst, the pick is the sharpest frame.

`app.py`'s `/api/scan` now calls `score_photo` internally. The SSE payload is
byte-for-byte unchanged (verified end to end through the Flask test client),
including the hex signature and the `skipped` event for an unreadable file.
`cull.py` and its CLI are not modified at all.

### `signature` as int, not hex

The brief's dataclass specifies `signature` as an int. JavaScript cannot hold
a 64-bit integer, so the wire format must be hex. Resolved by storing the int
in `PhotoScore.signature` (the brief's contract) and exposing
`signature_hex` for the serialisation boundary; `app.py` sends
`result.signature_hex`, which is identical to the old `f"{...:016x}"`.

### Bytes input and RAW/HEIC

`cull.load_image` is path-based because rawpy, pillow-heif and the EXIF reader
all open files by path — the same reason `storage_s3` syncs a bucket to disk
before working. `score_photo` therefore decodes JPEG/PNG straight from bytes
via OpenCV, and for RAW/HEIC-from-bytes writes a temporary file, loads it, and
always deletes it (verified: `score_photo` leaves no files behind). The Phase 3
worker downloads each S3 object to a path anyway, so the temp-file path is a
convenience, not the hot path.

## Consequences

- There is now one worker-safe entry point for scoring, ready for Phase 3, with
  no change to any existing behaviour.
- Regression tests (`tests/test_scoring.py`) pin `score_photo` to
  `cull`'s measurements bit-for-bit and `group_bursts` to the dashboard rule,
  so a future change that drifts either will fail CI.
- The burst rule now exists in two places — `scoring.group_bursts` and the
  browser's `findBursts` — with `BURST_BITS = 10` in both. A test asserts the
  server rule; a comment in each points at the other. If one changes, both must.
- `cull.py` still carries the measurements and the CLI. A later phase may move
  the measurements into `scoring.py` and have `cull` import them back, but that
  is deferred: it is a pure refactor with no behavioural gain today.

## Python version note

CI and the image target Python **3.14**. For Phase 0 this is fine: every pinned
dependency (opencv-python-headless, numpy, pillow, pillow_heif, rawpy, flask,
gunicorn) and boto3 have cp314 wheels, and the full suite passes on 3.14.4. The
open risk is Phase 2: ML runtimes (onnxruntime, torch) may not ship 3.14 wheels
yet. That decision is deferred to a Phase 2 ADR, which will either confirm 3.14
wheels exist or pin the worker image to 3.12/3.13. No change is made now.

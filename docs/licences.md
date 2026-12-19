# Licences

Every library, model, and weight file the project depends on, with its licence.
Kept current so the FYP report can state the licensing position accurately and
flag anything that is not freely usable. Academic use is fine for everything
here; this is a record, not a blocker.

Last reviewed: 2026-12-16 (Phase 2).

## Python libraries (runtime)

Versions are those pinned in `requirements.txt` and `requirements-aws.txt`.
Licence verified from the installed package metadata and, where metadata was
blank, from the project's canonical source.

| Library | Version | Licence | Notes |
|---|---|---|---|
| opencv-python-headless | 5.0.0.93 | Apache-2.0 | Permissive. Headless build, no libGL. |
| numpy | 2.5.4 | BSD-3-Clause | Permissive. (PyPI metadata blank; NumPy is BSD-3.) |
| pillow | 13.0.0 | MIT-CMU (HPND) | Permissive, BSD/MIT-style. |
| pillow_heif | 1.8.1 | BSD-3-Clause | Wrapper. See the HEVC/libde265 note below. |
| rawpy | 0.28.0 | MIT (wrapper) | Bundles **LibRaw**. See the LibRaw note below. |
| flask | 3.1.3 | BSD-3-Clause | Permissive. |
| gunicorn | 23.0.0 | MIT | Permissive. Container server only. |
| boto3 | 1.40.49 | Apache-2.0 | Optional (S3 mode / Phase 3). Permissive. |

Transitive dependencies pulled in by the above (werkzeug, jinja2, markupsafe,
itsdangerous, blinker, click, botocore, packaging) are all BSD-3-Clause, MIT,
or Apache-2.0 — the permissive family. No copyleft among them.

## ML libraries (optional, `requirements-ml.txt`)

Installed only for the ML scorer (`ml/`) and the evaluation experiment. All
permissive.

| Library | Version | Licence | Notes |
|---|---|---|---|
| onnxruntime | 1.32.0 | MIT | CPU inference. Chosen over torch for size — see ADR 0003. |
| onnx | 1.23.2 | Apache-2.0 | Model format; used to build/inspect models, not for inference. (PyPI metadata blank; ONNX is Apache-2.0.) |

Transitive ML dependencies (flatbuffers, protobuf) are Apache-2.0 / BSD — also
permissive.

## Licences that need a note

**LibRaw (bundled inside `rawpy`).** `rawpy` itself is MIT and, by its authors'
own statement, deliberately does not use or distribute GPL'd code. The LibRaw
library it wraps is dual-licensed under **LGPL-2.1** and **CDDL-1.0**; the
standard PyPI `rawpy` wheels ship the LGPL build (the GPL-only demosaic
algorithms live in a separate `rawpy-demosaic` package that is *not* used here).
LGPL is fine for this project: LibRaw is a dynamically linked shared library
loaded by a wheel, not statically linked into our own code, and nothing here is
redistributed as a closed binary. No action needed; recorded because "RAW
support" quietly brings an LGPL component into the stack and a thesis should
say so.
Sources: [rawpy LICENSE (MIT)](https://github.com/letmaik/rawpy/blob/master/LICENSE),
[rawpy setup.py note on avoiding GPL](https://github.com/letmaik/rawpy/blob/main/setup.py).
Content was rephrased for compliance with licensing restrictions.

**HEVC / libde265 (under `pillow_heif`).** `pillow_heif` is BSD-3-Clause, but
HEIC decoding ultimately relies on an HEVC decoder (libde265). HEVC is covered
by patent pools; decoding photos for a non-commercial academic project is not a
licensing problem, but if this ever became a commercial product the HEVC
patent position would need review. Flagged, not blocking.

## Models and weights

None yet. The Phase 2 framework (the `Scorer` interface, the ONNX plumbing, the
checksummed download script, the experiment harness) is in place, but no model
is registered. Each candidate model will be added to `ml/download_models.py` and
to this table **in the same change that adds the scorer using it, and before it
is used**, with its URL, SHA-256 and licence. Any non-commercial or
research-only licence will be flagged explicitly here. Weights are never
committed (see `.gitignore`); the download script fetches and checksum-verifies
them.

| Model | Purpose | File size | Licence | Flag |
|---|---|---|---|---|
| U²-Net small (`u2netp.onnx`) | Subject detection for subject-aware sharpness (candidate 1) | 4.4 MB | Apache-2.0 | none — permissive, OK for academic and commercial use |
| Real-ESRGAN `realesr-general-x4v3` (`realesr-general-x4v3.onnx`) | Generative AI enhancement (opt-in, non-destructive) | 4.9 MB | BSD-3-Clause (code); weights not separately stated | **flagged** — weights licence unconfirmed; fine for academic use, revisit before any commercial use |

**U²-Net (`u2netp`).** Salient-object-detection model from Qin et al.,
*Pattern Recognition* 106 (2020), upstream repo
[xuebinqin/U-2-Net](https://github.com/xuebinqin/U-2-Net), released under
**Apache-2.0**. The ONNX export used here is pinned by SHA-256 in
`ml/download_models.py` (`309c8469…76f4ddd8`) and fetched by the download
script, never committed. Apache-2.0 is permissive; no restriction for this
project. Content was rephrased for compliance with licensing restrictions.

**Real-ESRGAN (`realesr-general-x4v3`).** General-purpose generative super-
resolution / restoration model from Wang et al. (ICCVW 2021), upstream
[xinntao/Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN). The **code is
BSD-3-Clause**, but the authors have **not separately stated a licence for the
pretrained weights** — open issues
([#1015](https://github.com/xinntao/Real-ESRGAN/issues/1015),
[#1016](https://github.com/xinntao/Real-ESRGAN/issues/1016)) ask them to
confirm it and are unanswered. The common reading is that BSD-3 covers the
released weights too, but it is not spelled out. This is **not** a
non-commercial/research-only licence; it is permissive code with an unconfirmed
weights statement, acceptable for this academic FYP. Were this to become a
commercial product, the weights question would need a direct answer from the
authors first. The ONNX export is pinned by SHA-256 in `ml/download_models.py`
(`09b757ac…82b76fa4`) and fetched by the download script, never committed. It
powers the AI-enhance feature, which reverses the project's original "no
fabrication" principle — see `docs/decisions/0005`.
*(Content was rephrased for compliance with licensing restrictions.)*

## In-repo assets

| Asset | What | Licence | Note |
|---|---|---|---|
| `static/mascot.svg` | "The Culler" — the DedSec-style mascot/sticker on the dashboard | original work, part of this repo | **Not** the Watch Dogs / DedSec logo |

**The mascot.** `static/mascot.svg` is an original hand-drawn SVG (a hooded
figure with a camera for a head) made for this project. It deliberately does
**not** use Ubisoft's Watch Dogs or DedSec marks — those are trademarked and
would be an IP problem in an academic repo. It only follows the same *visual
style* (1-bit, hard-edged, wheatpaste-sticker look), which is not protectable.
No third-party asset, font, or clip-art is embedded; it is plain SVG shapes.

## How to refresh this list

```bash
for p in opencv-python-headless numpy pillow pillow-heif rawpy flask gunicorn boto3; do
  .venv/bin/python -m pip show "$p" | grep -iE "^(Name|Version|License):"
done
```

Where `License:` comes back blank, confirm from the project's own `LICENSE`
file rather than guessing, and record the source here.

#!/usr/bin/env python3
"""Fetch model weights, verified by checksum. Weights are never committed.

Model files are large and carry their own licences, so they stay out of git
(see .gitignore) and are fetched on demand into ml/models/. Every model is
pinned by a SHA-256 checksum: a download that does not match is rejected, so a
corrupted or swapped-out file can never be used by accident, and the thesis can
state exactly which bytes produced its numbers.

    .venv/bin/python ml/download_models.py            # fetch all registered
    .venv/bin/python ml/download_models.py --model <name>
    .venv/bin/python ml/download_models.py --list
    .venv/bin/python ml/download_models.py --verify    # check what is on disk

The registry starts empty of real models: each candidate (Phase 2) adds its
model here, with its URL, checksum and licence, in the same change that adds the
scorer that uses it - and its licence is recorded in docs/licences.md BEFORE it
is used. This keeps "which model, from where, under what licence" in one place.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent / "models"


@dataclass(frozen=True)
class ModelSpec:
    """One downloadable model: where it comes from, its checksum, its licence."""

    name: str
    filename: str
    url: str
    sha256: str
    licence: str
    source: str          # a human description / citation for the report

    @property
    def path(self) -> Path:
        return MODELS_DIR / self.filename


# Registry. Each candidate adds its model here with a URL, SHA-256 and licence,
# in the same change that adds the scorer using it.
REGISTRY: list[ModelSpec] = [
    ModelSpec(
        name="u2netp",
        filename="u2netp.onnx",
        # The small ("portable") U^2-Net, a salient-object-detection model: it
        # outputs a per-pixel map of where the subject is. The subject-aware
        # sharpness scorer uses that to measure sharpness inside the subject.
        # ~4.4MB, CPU-friendly, verified to run on Python 3.14.
        url="https://huggingface.co/edgetools/u2netp/resolve/main/u2netp.onnx",
        sha256="309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8",
        licence="Apache-2.0",
        source="U^2-Net (Qin et al., Pattern Recognition 2020), small variant, "
               "ONNX export; weights Apache-2.0 per the upstream repo.",
    ),
    ModelSpec(
        name="realesr-general-x4v3",
        filename="realesr-general-x4v3.onnx",
        # Real-ESRGAN general-purpose 4x upscaler/restorer. This is the GENERATIVE
        # AI-enhance model - it invents detail to restore a photo, which is the
        # opposite of the measurement-based auto-adjust. ~4.9MB, CPU-capable,
        # verified on Python 3.14. See docs/decisions/0005 for the deliberate
        # reversal of the "originals never modified / no fabrication" principle.
        url="https://huggingface.co/Heliosoph/realesrgan-onnx/resolve/main/"
            "realesr-general-x4v3.onnx",
        sha256="09b757accd747d7e423c1d352b3e8f23e77cc5742d04bae958d4eb8082b76fa4",
        # Code is BSD-3-Clause. The authors have not separately stated a licence
        # for the pretrained WEIGHTS; the common reading is that BSD-3 covers the
        # released weights too, but it is not spelled out. Fine for academic use;
        # flagged in docs/licences.md.
        licence="BSD-3-Clause (code); weights licence not separately stated",
        source="Real-ESRGAN realesr-general-x4v3 (Wang et al., ICCVW 2021), "
               "ONNX export; code BSD-3-Clause, weights licence unconfirmed.",
    ),
]


def _by_name(name):
    for spec in REGISTRY:
        if spec.name == name:
            return spec
    raise SystemExit(f"No model named {name!r}. Known: "
                     f"{', '.join(s.name for s in REGISTRY) or '(none yet)'}")


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(spec) -> bool:
    """True when the file on disk matches its pinned checksum."""
    if not spec.path.is_file():
        return False
    return sha256_of(spec.path) == spec.sha256


def download(spec, force=False):
    """Fetch one model and verify it. Refuses a checksum mismatch."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    if spec.path.is_file() and not force:
        if verify(spec):
            print(f"  ok (cached)  {spec.name}  {spec.path.name}")
            return spec.path
        print(f"  re-fetching  {spec.name}: on-disk checksum does not match")

    print(f"  downloading  {spec.name}  <- {spec.url}")
    tmp = spec.path.with_suffix(spec.path.suffix + ".part")
    urllib.request.urlretrieve(spec.url, tmp)     # noqa: S310 (pinned URL + checksum)
    got = sha256_of(tmp)
    if got != spec.sha256:
        tmp.unlink(missing_ok=True)
        raise SystemExit(
            f"CHECKSUM MISMATCH for {spec.name}:\n"
            f"  expected {spec.sha256}\n  got      {got}\n"
            f"Refusing to use it. The file was not saved.")
    tmp.replace(spec.path)
    print(f"  verified     {spec.name}  ({spec.licence})")
    return spec.path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", help="fetch just this one")
    parser.add_argument("--list", action="store_true", help="list registered models")
    parser.add_argument("--verify", action="store_true",
                        help="check checksums of what is already on disk")
    parser.add_argument("--force", action="store_true", help="re-download even if cached")
    args = parser.parse_args(argv)

    if args.list:
        if not REGISTRY:
            print("No models registered yet. Each Phase 2 candidate adds its "
                  "model here with a URL, SHA-256 and licence.")
            return 0
        for spec in REGISTRY:
            print(f"  {spec.name:16} {spec.filename:20} {spec.licence:14} {spec.source}")
        return 0

    specs = [_by_name(args.model)] if args.model else REGISTRY
    if not specs:
        print("No models registered yet - nothing to fetch.")
        return 0

    if args.verify:
        ok = True
        for spec in specs:
            good = verify(spec)
            ok = ok and good
            print(f"  {'OK ' if good else 'BAD'}  {spec.name}  {spec.path}")
        return 0 if ok else 1

    for spec in specs:
        download(spec, force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())

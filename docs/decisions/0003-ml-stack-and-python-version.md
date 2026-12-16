# 0003 — ML stack: ONNX Runtime (CPU), and Python 3.14 confirmed

- Status: accepted
- Date: 2026-12-16
- Phase: 2 (ML scoring stage)
- Supersedes the open Python-version risk left in ADR 0001.

## Context

Phase 2 adds ML scorers that must run in the Phase 3 cloud worker (ECS Fargate
and a Lambda-container variant) and be comparable to the classical scorer in a
fair experiment. Two choices had to be made before writing any model code: the
inference stack, and the Python version, because ADR 0001 flagged that ML
runtimes might not ship Python 3.14 wheels and the worker might need pinning to
3.12/3.13.

## Options

**Inference stack**
1. **PyTorch.** Most models are published for it. But a CPU torch wheel plus its
   dependencies is 800MB+, which bloats the worker image and its cold start -
   the two things Phase 3 and Phase 4 measure and the brief tells us to keep
   small and scale-to-zero.
2. **ONNX Runtime (CPU).** (chosen) The CPU runtime is ~20-50MB. Models from
   torch, TensorFlow or elsewhere export to the ONNX format, so this does not
   limit which models can be tried; it only fixes how they run. The brief
   explicitly prefers "CPU inference with ONNX Runtime to keep the container
   small."
3. TensorFlow. Same size objection as torch, less convenient export story.

**Python version**
1. Pin the worker to 3.12 or 3.13 pre-emptively, as ADR 0001 anticipated.
2. **Verify whether 3.14 works first, and only pin if it does not.** (chosen)

## Decision

**ONNX Runtime on CPU, and stay on Python 3.14.**

The Python-3.14 risk was tested, not assumed. In the sandbox (Python 3.14.4):

- `onnxruntime==1.32.0` ships a `cp314` manylinux wheel that installs cleanly.
- A real inference session runs: a ReLU model on `[-1, 0.5, 2.0]` returned
  `[0, 0.5, 2.0]`, and a GlobalAveragePool model over a 1x3xHxW input returns a
  1x3x1x1 output. `onnxruntime.get_available_providers()` lists
  `CPUExecutionProvider`.

So the worker does **not** need pinning to an older Python for ONNX Runtime. If
a specific *model export* later turns out to need a tool that lacks 3.14 wheels,
that is an export-time concern (done once, offline), not a runtime one, and does
not change the worker's Python.

CPU only, single-threaded by default in `OnnxModel`: the experiment is a fair
CPU-to-CPU comparison and the deployment target is a small CPU container.
Per-photo latency must not depend on the core count of whatever machine measured
it; a deployment can raise the thread counts.

## Consequences

- `requirements-ml.txt` pins `onnxruntime==1.32.0` (+ `onnx` for building and
  inspecting models). It is separate from `requirements.txt` and
  `requirements-aws.txt`: a plain local cull or the dashboard never installs it.
- CI installs `requirements-ml.txt` and the ONNX tests build a tiny synthetic
  model, so the real inference path is exercised on 3.14 in CI, not skipped.
- The worker image in Phase 3 stays small: ONNX Runtime CPU, not a torch stack.
- Models are fetched by `ml/download_models.py`, checksum-verified, never
  committed. The trade-off between baking weights into the image and fetching
  from S3 at start is deferred to a Phase 3 ADR, where it belongs.
- No GPU. Confirmed with the user: CPU-only is acceptable for the FYP. If a
  future quality model genuinely needs a GPU, that is a new ADR with its own
  cost note; nothing here assumes one.

## What this does not decide

Which models. Each candidate (subject-aware sharpness, embedding near-duplicate
detection, a pretrained quality model) is its own change with its own ADR and
its own licence entry, tried one at a time and kept only if it beats classical
on held-out shoots. This ADR only fixes the stack they all run on.

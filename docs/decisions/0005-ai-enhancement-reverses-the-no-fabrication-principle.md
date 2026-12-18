# 0005 — AI enhancement: a deliberate reversal of the "no fabrication" principle

- Status: accepted
- Date: 2026-12-18
- Phase: side feature (requested by the project owner), built on the Phase 2 ML stack

## Context

Photomation shipped with two stated principles, in the README and honoured
throughout the code:

1. **"Originals are never modified ... the tool only suggests."**
2. A specific, reasoned rejection of generative enhancement:
   *a model that "enhances" a photo by redrawing it is the wrong tool because it
   invents detail that was never in the frame — "fabrication, not editing" —
   which makes the export useless as a photograph.* The README even recorded
   that a discriminative model (labels pixels, paints none) would be a
   legitimate addition, while a generative one would not.

The project owner has now explicitly asked for **generative AI enhancement**:
a model that restores and invents detail. This directly contradicts principle 2
and, done naively, principle 1. This ADR records that reversal openly, because
an unexplained contradiction in an FYP is a problem, whereas a documented,
reasoned decision is defensible.

## Decision

Add a generative AI-enhance feature, Real-ESRGAN `realesr-general-x4v3`,
constrained so the reversal is contained and honest:

- **Non-destructive — principle 1 is kept literally true.** Enhancement never
  touches the original. It writes a NEW file under `output/enhanced/`. The
  input is only read. (Verified: the source file's bytes are unchanged after an
  enhance.)
- **Honestly labelled — principle 2's concern is surfaced, not hidden.** The
  feature is called "AI enhance (generative — alters content)" in the UI and
  returns `"kind": "ai-generative"` from the API. It sits apart from
  "Auto adjust", and the confirm dialog states plainly that it invents detail
  and is not the measurement-based adjust. Nobody can mistake a fabricated
  export for a measured one.
- **Opt-in, one photo at a time.** It is slow on CPU (see below), so there is
  no automatic pass over a shoot; a person chooses to enhance a specific photo.

## Why this is acceptable for the project, despite reversing a principle

The README's objection stands for the *default culling/editing pipeline*: a
tool that silently redraws every export would indeed produce photographs that
are no longer the photographer's. This feature does not do that. It is an
explicit, separate, labelled action that produces a clearly-marked derivative
file, leaving the original and the normal pipeline untouched. The principle
"the photographer makes every creative decision" is actually preserved: using
AI enhance is itself a decision the photographer takes, per photo.

It remains a genuine tension, and the report should present it as one rather
than pretend it away.

## The model, measured (not assumed)

Real-ESRGAN `realesr-general-x4v3`, ONNX, run on the project's target Python
(3.14.4), CPU only:

| Fact | Value |
|---|---|
| File size | 4.87 MB (`realesr-general-x4v3.onnx`) |
| SHA-256 | `09b757accd747d7e423c1d352b3e8f23e77cc5742d04bae958d4eb8082b76fa4` |
| Runs on Python 3.14 | yes |
| Speed (1 CPU thread) | ~0.29 s for 128→512 px; ~1.15 s per 256 px tile; ~4.9 s for 512→2048 px |
| Real restoration? | on a degraded structured image, sharpness rose to ~296 vs ~8 for plain bicubic upscaling |

Because 4× inference cost grows with input area, `enhance_file` caps the input's
long edge (default 1200 px) before upscaling, so one enhance stays in the
seconds range rather than minutes on a full-resolution frame. Inference is
tiled (256 px tiles, 16 px overlap trimmed) so memory stays bounded.

## Licence — and an honest flag (project rule 9)

- **Real-ESRGAN code is BSD-3-Clause** (permissive), upstream
  [xinntao/Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN).
- **The pretrained weights do not carry a separately stated licence.** Open
  upstream issues ([#1015](https://github.com/xinntao/Real-ESRGAN/issues/1015),
  [#1016](https://github.com/xinntao/Real-ESRGAN/issues/1016)) ask the authors
  to confirm the weights' terms; they are unanswered. The common reading is that
  BSD-3 covers the released weights too, but it is not spelled out.
- **Decision:** this is **not** a non-commercial/research-only licence (the case
  where the plan was to stop and ask the owner). It is permissive code with an
  unconfirmed weights statement, which is acceptable for academic FYP use. It is
  recorded and flagged in `docs/licences.md`. Were this to become a commercial
  product, the weights-licence question would need a direct answer from the
  authors first.
  *(Content was rephrased for compliance with licensing restrictions.)*

## Consequences

- `ml/enhance.py` (the Enhancer), `POST /api/enhance/<name>`,
  `GET /api/enhanced/<name>`, `GET /api/enhance/status`, and an "AI enhance"
  button on the Edit page. The button is hidden unless the model is installed.
- This touches the **scope-frozen grading UI**, by the project owner's explicit
  exception, kept to a single button + its handler.
- The weights are ~4.9 MB, checksummed in `ml/download_models.py`, never
  committed.
- The report now has to explain why a culling tool contains a generative
  enhancer; this ADR is that explanation.
- If the owner later decides the reversal is wrong, the feature is isolated
  (one module, a few routes, one button) and can be removed without disturbing
  the culling pipeline or the thesis's first three contributions.

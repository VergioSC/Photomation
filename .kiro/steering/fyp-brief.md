---
inclusion: always
---

# Photomation FYP — standing rules for every session

This project is the basis of a BSc IT (Cloud Engineering) Final Year Project at
Asia Pacific University.

**FYP title:** *A Scalable Cloud-Native Pipeline for Automated Photo Culling
Using Machine Learning and Event-Driven Architecture.*

The full agent brief lives in `CLAUDE.md` at the repo root. Read it at the start
of any substantial piece of work. The rules below are the always-apply subset.

## The three thesis contributions
1. An event-driven, cloud-native AWS pipeline (S3 → SQS → autoscaling workers →
   DynamoDB → aggregator), all Terraform, deployed via CI/CD.
2. An ML scoring stage (subject-aware sharpness / embedding near-duplicate
   detection / pretrained quality model) evaluated against the classical scorer
   on photographer-labelled data.
3. A rigorous evaluation: accuracy, scalability, cost per 1,000 photos,
   resilience, with the current single-container app as the baseline.

## Product principles (never break)
- Originals are never modified or deleted. The tool only suggests.
- The photographer makes every creative decision.

## Ground rules (apply to every phase)
1. **Read before changing.** Don't rewrite code that works.
2. **Keep the suite green.** `python tests/run_all.py` must pass at every
   commit. Plain-assert style, no new test framework without approval. Add
   tests for everything new.
3. **Scope freeze.** Do NOT modify or extend `edit.py`, `grade.py`, `lut.py`,
   `recipes.py`, `masks.py`, `recipes/`, or the grading UI. Touch them only if a
   refactor forces a trivial import change.
4. **Small steps.** One branch per phase, small commits with clear messages.
5. **Ask when it matters.** On decisions with real trade-offs (cost, security,
   architecture) propose 2–3 options with a recommendation and wait. Record
   every significant decision as an ADR in `docs/decisions/NNN-title.md`.
6. **Honesty.** Never claim something works unless it was run. Report failures
   and negative findings plainly, including when classical beats ML.
7. **Cost and safety.**
   - Never commit secrets, keys, or personal photos. `.gitignore` datasets,
     weights, `*.tfstate`, `.terraform/`, `.env`.
   - NEVER run `terraform apply`/`destroy` or anything that creates or deletes
     real AWS resources. Write code, run `terraform fmt`/`validate`, and hand
     over the exact commands.
   - Tests must not call real AWS (stubs, moto, or LocalStack).
   - Build the AWS Budget alarm module FIRST, before any other billable
     resource. Tag every resource `project=photomation-fyp`.
   - Avoid always-on cost (NAT gateways, idle GPU, provisioned DBs). Prefer VPC
     endpoints, on-demand DynamoDB, scale-to-zero. Region is a variable
     (default `ap-southeast-1`).
8. **Dependencies.** Minimal and pinned. Check wheels exist for the target
   Python version before choosing an ML library. CI is on Python 3.14; ML
   wheels may not exist there — pin the worker image to 3.12/3.13 if needed and
   record it in an ADR.
9. **Licences.** Keep `docs/licences.md` listing every model, weight, and
   library with its licence. Flag non-commercial licences.
10. **Start of each phase:** give a short plan (files to change, new files,
    risks, open questions) and wait for go-ahead. Work one phase at a time; do
    not start a phase until told to.

## Current repo facts
- `cull.py`: classical scoring — `blur_score_of` (Laplacian variance),
  `signature_of` (64-bit dHash), `exposure_of`, `find_photos`, `load_image`
  (JPEG/PNG/HEIC/RAW). Default blur threshold 100.
- `app.py`: Flask; `/api/scan` scores the whole batch in one request over SSE.
- `storage.py` / `storage_s3.py`: `LocalStorage` and `S3Storage`
  (`sync_down` pulls the whole bucket, then runs locally).
- `config.py`: all settings from `PHOTOMATION_*` env vars.
- Tests are plain asserts run by `tests/run_all.py`.
- No ML, no Terraform, no queue yet.
